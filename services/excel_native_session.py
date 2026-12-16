# -*- coding: utf-8 -*-

"""Excel原生应用发现及线程内COM生命周期；不打开或保存工作簿。

VBA和工作表读取共用同一发现机制，PID只组织窗口候选，
应用身份仍来自IUnknown。具体内容读取由各用途的读取器承担。
"""

import ctypes
import os
import uuid


OBJID_NATIVEOM = 0xFFFFFFF0


class ExcelConnectionUnavailable(OSError):
    """已发现窗口但未取得可访问应用；不等同于已确认编辑状态。"""


class ExcelNativeSession:
    def __init__(self):
        if os.name != "nt":
            raise OSError("已打开Excel读取只支持Windows")
        import pythoncom
        import pywintypes
        import win32com.client
        import win32gui
        import win32process

        self.pythoncom = pythoncom
        self.com_error = pywintypes.com_error
        self.window_error = pywintypes.error
        self.client = win32com.client
        self.gui = win32gui
        self.process = win32process
        self._applications = []
        self.connection_recovery = None
        self.initialized = False

        # 本线程必须取得STA；CoInitialize会隐藏线程模型冲突，
        # 不能用其正常返回认证本项目明确要求的线程模型。
        # 只有本次初始化成功，close才拥有一次反初始化责任。
        self.pythoncom.CoInitializeEx(
            self.pythoncom.COINIT_APARTMENTTHREADED,
        )
        self.initialized = True

    def _identity(self, obj):
        return obj._oleobj_.QueryInterface(self.pythoncom.IID_IUnknown)

    def _native_window(self, hwnd):
        from ctypes import wintypes

        class Guid(ctypes.Structure):
            _fields_ = (
                ("data1", ctypes.c_uint32),
                ("data2", ctypes.c_uint16),
                ("data3", ctypes.c_uint16),
                ("data4", ctypes.c_ubyte * 8),
            )

        iid = Guid.from_buffer_copy(
            uuid.UUID("00020400-0000-0000-C000-000000000046").bytes_le
        )
        oleacc = ctypes.WinDLL("oleacc")
        access = oleacc.AccessibleObjectFromWindow
        access.argtypes = (
            wintypes.HWND, wintypes.DWORD,
            ctypes.POINTER(Guid), ctypes.POINTER(ctypes.c_void_p),
        )
        access.restype = ctypes.c_long
        pointer = ctypes.c_void_p()
        result = access(hwnd, OBJID_NATIVEOM, ctypes.byref(iid), ctypes.byref(pointer))
        if result < 0:
            raise OSError(
                "Excel原生窗口无法取得对象；"
                f"HWND={hwnd}，HRESULT=0x{result & 0xFFFFFFFF:08X}。"
                "请核对Excel状态和权限；未打开磁盘副本。"
            )
        if not pointer.value:
            raise OSError("Excel原生窗口返回空接口")
        try:
            interface = self.pythoncom.ObjectFromAddress(
                pointer.value, self.pythoncom.IID_IDispatch,
            )
            return self.client.Dispatch(interface)
        finally:
            table = ctypes.cast(
                pointer, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)),
            ).contents
            release = ctypes.WINFUNCTYPE(
                ctypes.c_ulong, ctypes.c_void_p,
            )(table[2])
            release(pointer)

    def _discover_once(self, check_cancel):
        windows = []
        groups = {}

        def top_window(hwnd, context):
            if self.gui.GetClassName(hwnd) == "XLMAIN":
                windows.append(hwnd)
            return True

        try:
            self.gui.EnumWindows(top_window, None)
            for hwnd in windows:
                check_cancel()
                _, process_id = self.process.GetWindowThreadProcessId(hwnd)
                group = groups.setdefault(
                    process_id, {"roots": [], "candidates": []},
                )
                group["roots"].append(hwnd)

                def child_window(child, context):
                    if self.gui.GetClassName(child) == "EXCEL7":
                        if child not in group["candidates"]:
                            group["candidates"].append(child)
                    return True

                self.gui.EnumChildWindows(hwnd, child_window, None)
        except self.window_error as error:
            raise OSError(
                f"Excel原生窗口枚举失败，未回退磁盘来源。\n{error}"
            ) from error

        unresolved = []
        for process_id, group in groups.items():
            check_cancel()
            acquired = False
            failures = []
            for child in group["candidates"]:
                check_cancel()
                try:
                    native = self._native_window(child)
                    try:
                        application = native.Application
                    except AttributeError as error:
                        # 仅处理这个明确的外部包装getter，不包围业务代码。
                        raise ExcelConnectionUnavailable(
                            "Excel原生对象暂未提供Application成员；"
                            "请结束单元格编辑或关闭Excel对话框后重试。"
                            "若仍失败，请查看诊断日志。"
                        ) from error
                    identifier = self._identity(application)
                except (OSError, self.com_error) as error:
                    failures.append(f"EXCEL7 HWND={child}：{error}")
                    continue
                acquired = True
                if not any(
                    identifier == original
                    for _, original, _ in self._applications
                ):
                    self._applications.append(
                        (application, identifier, process_id),
                    )
            if not acquired:
                roots = ", ".join(str(hwnd) for hwnd in group["roots"])
                detail = (
                    "\n".join(failures) if failures else
                    "该进程的XLMAIN下没有EXCEL7原生候选。"
                )
                unresolved.append(
                    f"PID={process_id}，XLMAIN HWND={roots}\n{detail}"
                )
        check_cancel()
        if unresolved:
            raise ExcelConnectionUnavailable(
                "以下Excel进程未能取得可访问原生对象：\n"
                + "\n\n".join(unresolved)
                + "\n不能据此认定没有打开工作簿。"
                "本次停止，不发布其他实例的通过子集，"
                "不启动Excel或打开磁盘副本。"
            )

    def _discover_applications(self, check_cancel):
        """只重试尚未取得应用的发现，不重放采集或工作改变。"""
        from traceback import clear_frames

        while True:
            check_cancel()
            try:
                return self._discover_once(check_cancel)
            except ExcelConnectionUnavailable as error:
                recovery = self.connection_recovery
                if recovery is None:
                    raise
                # 已退出发现帧不得在等待决定时继续持有原生局部引用。
                clear_frames(error.__traceback__)
                decision = recovery(str(error))
                check_cancel()
                if decision == "retry":
                    continue
                if decision == "cancel":
                    from services.excel_failure import ExcelTaskCancelled

                    raise ExcelTaskCancelled(
                        "用户已取消Excel连接，停止本次任务；"
                        "未因本次连接开始正文采集或工作修改。"
                    ) from None
                raise TypeError("Excel连接决定必须为retry或cancel") from error

    def close(self):
        self.connection_recovery = None
        self._applications.clear()
        if self.initialized:
            self.pythoncom.CoUninitialize()
            self.initialized = False
