# -*- coding: utf-8 -*-

from tkinter import TclError


_popup_stack = []


def _window_exists(window):
    try:
        return bool(window.winfo_exists())
    except TclError:
        return False


def is_descendant_or_self(widget, ancestor):
    if widget is None or ancestor is None:
        return False
    while widget is not None:
        if widget is ancestor:
            return True
        widget = widget.master
    return False


def get_focus_owner(window):
    try:
        return window.focus_displayof()
    except TclError:
        return None


def cleanup_popup_stack():
    _popup_stack[:] = [
        record for record in _popup_stack if _window_exists(record["window"])
    ]


def _visible_popup_records(root=None):
    cleanup_popup_stack()
    return [
        record for record in _popup_stack
        if (root is None or record["window"]._root() is root)
        and record["window"].state() not in ("withdrawn", "iconic")
    ]


def _popup_report(record, message):
    callback = record.get("report")
    if callback is not None:
        callback(message)


def activate_popup(window):
    """明确打开或返回浮窗时取得交互，不改变正文光标或选区。"""
    if not _window_exists(window) or window.state() in ("withdrawn", "iconic"):
        return False
    root = window._root()
    modal = root.grab_current()
    if modal is not None and not (
        is_descendant_or_self(window, modal)
        or is_descendant_or_self(modal, window)
    ):
        return False
    window.lift()
    window.focus_force()
    acquired = is_descendant_or_self(get_focus_owner(root), window)
    record = next(
        (value for value in _popup_stack if value["window"] is window), None,
    )
    if record is not None:
        _popup_report(
            record, "收藏浮窗交互取得：" + ("已确认" if acquired else "尚未确认"),
        )
    return acquired


def _native_application_focus(root, records):
    """Tk无焦点时只判断应用是否真正离开，不查询原生确认正文。"""
    if root.tk.call("tk", "windowingsystem") != "win32":
        return None
    import ctypes
    from ctypes import wintypes

    user = ctypes.WinDLL("user32", use_last_error=True)
    foreground = user.GetForegroundWindow
    foreground.argtypes = ()
    foreground.restype = wintypes.HWND
    ancestor = user.GetAncestor
    ancestor.argtypes = (wintypes.HWND, wintypes.UINT)
    ancestor.restype = wintypes.HWND
    current = foreground()
    if not current:
        return None
    windows = {root}
    for record in records:
        window = record["window"]
        windows.add(window)
        windows.add(window.master.winfo_toplevel())
    return any(
        current == ancestor(window.winfo_id(), 2)
        for window in windows if _window_exists(window)
    )


def focus_window(window):
    if _window_exists(window):
        window.deiconify()
        window.lift()
        window.focus_set()


def _install_observer(root):
    """解释器级监听只安装一次，不删除其他组件的全局监听。"""
    if getattr(root, "_zipatch_popup_observer_installed", False):
        return
    root._zipatch_popup_observer_installed = True
    root._zipatch_popup_validation_id = None

    def schedule(event=None):
        if getattr(root, "_zipatch_closing", False):
            return
        if root._zipatch_popup_validation_id is None:
            root._zipatch_popup_validation_id = root.after_idle(validate)

    def validate():
        root._zipatch_popup_validation_id = None
        if not getattr(root, "_zipatch_closing", False):
            validate_temporary_popups(root)

    def destroyed(event):
        if event.widget is root:
            if root._zipatch_popup_validation_id is not None:
                root.after_cancel(root._zipatch_popup_validation_id)
                root._zipatch_popup_validation_id = None
            _popup_stack[:] = [
                record for record in _popup_stack
                if record["window"]._root() is not root
            ]

    def escape(event=None):
        # 非模态浮窗打开后，键盘仍可能由主窗输入框接收。
        # 解释器级入口只关闭当前根窗口的栈顶登记窗，不清空整栈。
        if _visible_popup_records(root):
            close_top_popup(root)
            return "break"
        return None

    root.bind_all("<FocusIn>", schedule, add="+")
    root.bind_all("<FocusOut>", schedule, add="+")
    root.bind_all("<ButtonRelease>", schedule, add="+")
    root.bind_all("<Escape>", escape, add="+")
    root.bind("<Destroy>", destroyed, add="+")


def validate_temporary_popups(root=None):
    records = _visible_popup_records(root)
    if not records:
        return
    owner = records[-1]["window"]._root()
    focused = get_focus_owner(owner)
    if focused is None and _native_application_focus(owner, records) is not False:
        # 应用内部暂时无可查询焦点不能证明离开；
        # 原生确认期间由所属操作许可保护。
        return
    for record in list(records):
        if not record["close_on_focus_out"] or record.get("closing", False):
            continue
        permission = record["dismissal_allowed"]
        if permission is not None and not permission():
            continue
        window = record["window"]
        if not _window_exists(window):
            continue
        if is_descendant_or_self(focused, window):
            continue
        if any(
            is_descendant_or_self(focused, guard)
            for guard in record["focus_guard_widgets"]
        ):
            continue
        if any(
            child["window"] is not window
            and is_descendant_or_self(child["window"], window)
            for child in records
        ):
            continue
        close_registered_popup(window, restore_focus=False, trigger="focus_out")


def restore_editor_interaction(widget):
    """明确编辑操作结束后的有条件恢复，不用于浮窗自动关闭抢焦点。"""
    if not _window_exists(widget):
        return False
    root = widget._root()
    if (
        getattr(root, "_zipatch_closed", False)
        or getattr(root, "_zipatch_closing", False)
        or str(widget.cget("state")) != "normal"
    ):
        return False
    owner = widget.winfo_toplevel()
    modal = root.grab_current()
    if modal is not None and modal is not owner:
        return False
    focused = get_focus_owner(root)
    if focused is not None and not is_descendant_or_self(focused, owner):
        return False
    if root.tk.call("tk", "windowingsystem") == "win32":
        if root.tk.getboolean(owner.attributes("-disabled")):
            return False
    # 用户明确返回本窗口编辑，且没有新的交互拥有者。
    # Windows 上 focus_set 可能只更新 Tk 记录，未取得实际输入归属。
    owner.lift()
    widget.focus_force()
    return True


def release_modal_control(window):
    context = getattr(window, "_zipatch_modal_context", None)
    if context is None:
        return
    del window._zipatch_modal_context
    root = window._root()
    if (
        not _window_exists(root)
        or getattr(root, "_zipatch_closed", False)
    ):
        return
    # 准备退出不是正式销毁；诊断返回后仍须归还原模态控制。
    # 被其他窗口取得或已经主动释放时，不恢复过期前置上下文。
    if root.grab_current() is not window:
        return
    previous_grab, previous_focus = context
    window.grab_release()
    if previous_grab is not None and _window_exists(previous_grab):
        previous_grab.grab_set()
    # 退出准备期间只归还模态所有权，不强制激活正文编辑。
    if getattr(root, "_zipatch_closing", False):
        return
    focused = get_focus_owner(root)
    if (
        previous_focus is not None and _window_exists(previous_focus)
        and (focused is None or is_descendant_or_self(focused, window))
        and (
            previous_grab is None
            or is_descendant_or_self(previous_focus, previous_grab)
        )
    ):
        if "state" not in previous_focus.keys():
            previous_focus.focus_set()
        elif str(previous_focus.cget("state")) == "normal":
            restore_editor_interaction(previous_focus)


def take_modal_control(window):
    """取得者拥有归还边界；显式 destroy 在真实销毁之前归还。"""
    if hasattr(window, "_zipatch_modal_context"):
        raise RuntimeError("窗口不能重复取得模态控制")
    root = window._root()
    window._zipatch_modal_context = (
        root.grab_current(), get_focus_owner(root),
    )
    window.grab_set()
    original_destroy = window.destroy

    def destroy():
        release_modal_control(window)
        original_destroy()

    window.destroy = destroy

    def destroyed(event):
        if event.widget is window:
            # 父窗口整体销毁等不经过实例 destroy 的路径：
            # 只在仍拥有控制时归还，不复活已改变的上下文。
            release_modal_control(window)

    window.bind("<Destroy>", destroyed, add="+")


def register_popup(
    window, close_callback=None, focus_on_register=True,
    close_on_focus_out=False, focus_guard_widgets=None,
    prepare_close=None, exit_blocker=False, dismissal_allowed=None,
    return_widget=None, report=None,
):
    cleanup_popup_stack()
    unregister_popup(window, restore_context=False)
    root = window._root()
    _install_observer(root)
    record = {
        "window": window,
        "close_callback": close_callback,
        "prepare_close": prepare_close,
        "exit_blocker": exit_blocker,
        "close_on_focus_out": close_on_focus_out,
        "focus_guard_widgets": list(focus_guard_widgets or []),
        "dismissal_allowed": dismissal_allowed,
        "return_widget": return_widget if return_widget is not None else get_focus_owner(root),
        "report": report,
        "closing": False,
        "bindings": [],
    }
    _popup_stack.append(record)

    def escape(event=None):
        close_top_popup(root)
        return "break"

    record["bindings"].append((
        "<Escape>", window.bind("<Escape>", escape, add="+"),
    ))
    window.protocol(
        "WM_DELETE_WINDOW",
        lambda: close_registered_popup(window, trigger="window_close"),
    )

    def destroyed(event):
        if event.widget is window:
            unregister_popup(window)

    record["bindings"].append((
        "<Destroy>", window.bind("<Destroy>", destroyed, add="+"),
    ))
    if focus_on_register:
        focus_window(window)
    elif window.state() not in ("withdrawn", "iconic"):
        window.lift()


def unregister_popup(window, restore_context=True):
    if restore_context:
        release_modal_control(window)
    removed = [
        record for record in _popup_stack if record["window"] is window
    ]
    _popup_stack[:] = [
        record for record in _popup_stack if record["window"] is not window
    ]
    for record in removed:
        for sequence, identifier in record.get("bindings", ()):
            if identifier is not None:
                window.unbind(sequence, identifier)
        record["bindings"].clear()


def _return_popup_interaction(root, record):
    if (
        not _window_exists(root)
        or getattr(root, "_zipatch_closed", False)
        or getattr(root, "_zipatch_closing", False)
    ):
        return False
    modal = root.grab_current()
    target = record.get("return_widget") if record is not None else None
    if target is not None and (
        not _window_exists(target)
        or not target.winfo_ismapped()
        or ("state" in target.keys() and str(target.cget("state")) != "normal")
    ):
        target = None
    if modal is not None:
        if target is None or not is_descendant_or_self(target, modal):
            target = modal
    elif target is None:
        visible = _visible_popup_records(root)
        if visible:
            target = visible[-1]["window"]
    if target is None:
        return False
    owner = target.winfo_toplevel()
    if owner.state() in ("withdrawn", "iconic"):
        return False
    owner.lift()
    target.focus_force()
    return is_descendant_or_self(get_focus_owner(root), target)


def close_registered_popup(window, restore_focus=True, *, trigger="active"):
    cleanup_popup_stack()
    root = window._root()
    if getattr(root, "_zipatch_closing", False):
        return False
    record = next(
        (record for record in _popup_stack if record["window"] is window), None,
    )
    if record is not None:
        if record["closing"]:
            return False
        permission = record["dismissal_allowed"]
        if permission is not None and not permission():
            _popup_report(record, "收藏浮窗关闭被拒绝：" + trigger + "；操作仍在进行")
            return False
        record["closing"] = True
    completed = False
    try:
        if record is not None and record["close_callback"] is not None:
            if record["close_callback"]() is False:
                _popup_report(record, "收藏浮窗关闭被拒绝：" + trigger)
                return False
        elif _window_exists(window):
            window.destroy()
        if _window_exists(window) and window.state() not in ("withdrawn", "iconic"):
            # 回调没有完成关闭，不删除仍有效的登记。
            if record is not None:
                _popup_report(record, "收藏浮窗关闭未完成：" + trigger + "；窗口仍可见")
            return False
        completed = True
        if not _window_exists(window):
            unregister_popup(window)
        # 非模态诊断窗隐藏后保留登记，显示时无需重建日志或回调。
        restored = _return_popup_interaction(root, record) if restore_focus else False
        if record is not None:
            _popup_report(
                record,
                "收藏浮窗关闭完成：" + trigger
                + ("；交互归还=" + ("已确认" if restored else "无适用目标或尚未确认")
                   if restore_focus else "；保留用户新焦点，未主动归还"),
            )
        return True
    finally:
        if record is not None:
            record["closing"] = False


def close_top_popup(root=None):
    records = _visible_popup_records(root)
    if records:
        return close_registered_popup(records[-1]["window"], trigger="escape")
    return True


def focus_top_popup(root=None):
    records = _visible_popup_records(root)
    if records:
        # 隐藏诊断窗不参与，恢复不调用deiconify。
        activate_popup(records[-1]["window"])


def exit_registered_popup(root):
    """只返回实际可交互的栈顶，隐藏诊断窗不阻挡查找栏。"""
    records = _visible_popup_records(root)
    return records[-1]["window"] if records else None


def exit_blocking_popup(root):
    cleanup_popup_stack()
    for record in reversed(_popup_stack):
        if record["window"]._root() is root and record["exit_blocker"]:
            return record["window"]
    return None


def prepare_all_for_exit(root):
    """只处理草稿决策，不关闭窗口；最终保存失败或取消时保持窗口原状。"""
    cleanup_popup_stack()
    for record in reversed(list(_popup_stack)):
        if record["window"]._root() is not root:
            continue
        callback = record["prepare_close"]
        if callback is not None and not callback():
            focus_window(record["window"])
            return False
    return True

def center_window(win, width=980, height=760):
    """调用方传入存活窗口；几何设置失败自然暴露，不伪装完成。"""
    win.update_idletasks()
    sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
    x = int((sw - width) / 2)
    y = int((sh - height) / 3)
    win.geometry(f"{width}x{height}+{x}+{y}")


def raise_and_focus(win):
    """窗口拥有唯一临时置顶回调；销毁取消，具体错误自然传播。"""
    pending = getattr(win, "_zipatch_raise_after_id", None)
    if pending is not None:
        win.after_cancel(pending)
        win._zipatch_raise_after_id = None

    if getattr(win, "_zipatch_raise_destroy_binding", None) is None:
        def cancel_on_destroy(event):
            if event.widget is not win:
                return
            pending = win._zipatch_raise_after_id
            if pending is not None:
                win.after_cancel(pending)
                win._zipatch_raise_after_id = None

        win._zipatch_raise_after_id = None
        win._zipatch_raise_destroy_binding = win.bind(
            "<Destroy>", cancel_on_destroy, add="+",
        )

    def restore_topmost():
        win._zipatch_raise_after_id = None
        if win.winfo_exists():
            win.attributes("-topmost", False)

    win.deiconify()
    win.lift()
    win.attributes("-topmost", True)
    win.focus_force()
    win._zipatch_raise_after_id = win.after(200, restore_topmost)
