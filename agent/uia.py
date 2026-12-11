"""Direct Windows UI Automation via comtypes (v2.9).

Replaces the old automation stack, whose native DLLs kept failing
to load on the user's PC. comtypes talks to UIAutomationCore.dll -
a DLL that ships with Windows itself - so there is no extra native
dependency to break.

Only plain data (name / type / rect / hwnd / runtime id) ever leaves
this module: COM element pointers belong to the thread/apartment
that created them, so clicks re-find the element in a fresh UIA
session and invoke it there, falling back to a mouse click.
"""
import sys
import time

try:
    import comtypes
    import comtypes.client
    HAS_UIA = sys.platform == "win32"
except Exception:
    comtypes = None
    HAS_UIA = False

# UIA control type ids -> friendly names (UIAutomationClient constants).
TYPE_NAMES = {
    50000: "Button", 50002: "CheckBox", 50003: "ComboBox",
    50004: "Edit", 50005: "Hyperlink", 50007: "ListItem",
    50011: "MenuItem", 50013: "RadioButton", 50019: "TabItem",
    50024: "TreeItem", 50031: "SplitButton",
}
CLICKABLE_IDS = tuple(TYPE_NAMES)
FIELD_TYPES = {"Edit", "ComboBox"}

# Property / pattern / scope ids (stable UIA constants).
_PROP_CONTROL_TYPE = 30003
_PATTERN_INVOKE = 10000
_PATTERN_SELECTION_ITEM = 10010
_PATTERN_EXPAND_COLLAPSE = 10005
_PATTERN_TOGGLE = 10015
_SCOPE_CHILDREN = 2
_SCOPE_DESCENDANTS = 4

_uiamod = None


def _load_module():
    """Generate/load the UIAutomationClient COM wrapper (cached)."""
    global _uiamod
    if _uiamod is None:
        comtypes.client.GetModule("UIAutomationCore.dll")
        from comtypes.gen import UIAutomationClient
        _uiamod = UIAutomationClient
    return _uiamod


class _Session:
    """One UIA session on the calling thread (COM init/uninit)."""

    def __enter__(self):
        comtypes.CoInitialize()
        self.mod = _load_module()
        self.uia = comtypes.client.CreateObject(
            self.mod.CUIAutomation, interface=self.mod.IUIAutomation)
        return self

    def __exit__(self, *exc):
        try:
            comtypes.CoUninitialize()
        except Exception:
            pass
        return False

    def clickable_condition(self):
        cond = None
        for tid in CLICKABLE_IDS:
            c = self.uia.CreatePropertyCondition(_PROP_CONTROL_TYPE, tid)
            cond = c if cond is None else self.uia.CreateOrCondition(cond, c)
        return cond

    def find_clickable(self, root_element, limit=400):
        """Descendant clickable elements of root_element (raw COM list)."""
        try:
            arr = root_element.FindAll(_SCOPE_DESCENDANTS,
                                       self.clickable_condition())
        except Exception:
            return []
        out = []
        try:
            count = min(int(arr.Length), limit)
        except Exception:
            return []
        for i in range(count):
            try:
                out.append(arr.GetElement(i))
            except Exception:
                continue
        return out

    def top_windows(self):
        """Visible top-level window elements (desktop children)."""
        try:
            root = self.uia.GetRootElement()
            arr = root.FindAll(_SCOPE_CHILDREN,
                               self.uia.CreateTrueCondition())
            return [arr.GetElement(i) for i in range(int(arr.Length))]
        except Exception:
            return []

    def element_from_hwnd(self, hwnd):
        try:
            return self.uia.ElementFromHandle(int(hwnd))
        except Exception:
            return None

    def focused_element(self):
        try:
            return self.uia.GetFocusedElement()
        except Exception:
            return None


def _rect(el):
    r = el.CurrentBoundingRectangle
    return int(r.left), int(r.top), int(r.right), int(r.bottom)


def _runtime_id(el):
    try:
        rid = el.GetRuntimeId()
        return tuple(int(x) for x in rid) if rid else ()
    except Exception:
        return ()


def element_data(el):
    """Plain-data snapshot of one element, or None if unusable."""
    try:
        type_id = int(el.CurrentControlType)
        ctype = TYPE_NAMES.get(type_id)
        if ctype is None:
            return None
        if el.CurrentIsOffscreen:
            return None
        left, top, right, bottom = _rect(el)
        return {
            "name_raw": (el.CurrentName or "").strip(),
            "type": ctype,
            "rect": (left, top, right, bottom),
            "center": ((left + right) // 2, (top + bottom) // 2),
            "is_field": ctype in FIELD_TYPES,
            "runtime_id": _runtime_id(el),
            "enabled": bool(el.CurrentIsEnabled),
        }
    except Exception:
        return None


def window_data(el):
    """Plain-data snapshot of a top-level window element."""
    try:
        left, top, right, bottom = _rect(el)
        return {
            "hwnd": int(el.CurrentNativeWindowHandle or 0),
            "title": (el.CurrentName or "").strip(),
            "class_name": el.CurrentClassName or "",
            "rect": (left, top, right, bottom),
        }
    except Exception:
        return None


def _try_patterns(el, mod):
    """Invoke / Select / Toggle / Expand - first that works wins."""
    for pattern_id, iface_name, method in (
            (_PATTERN_INVOKE, "IUIAutomationInvokePattern", "Invoke"),
            (_PATTERN_SELECTION_ITEM,
             "IUIAutomationSelectionItemPattern", "Select"),
            (_PATTERN_TOGGLE, "IUIAutomationTogglePattern", "Toggle"),
            (_PATTERN_EXPAND_COLLAPSE,
             "IUIAutomationExpandCollapsePattern", "Expand")):
        try:
            pattern = el.GetCurrentPattern(pattern_id)
            if not pattern:
                continue
            iface = getattr(mod, iface_name)
            getattr(pattern.QueryInterface(iface), method)()
            return True
        except Exception:
            continue
    return False


def invoke_item(item):
    """Re-find a scanned element and invoke it. True on success.

    Matching is by runtime id first, then name+type+nearby rect, so a
    page that shifted a few pixels still taps the right spot.
    """
    if not HAS_UIA:
        return False
    hwnd = item.get("hwnd") or 0
    rid = item.get("runtime_id") or ()
    try:
        with _Session() as s:
            root = s.element_from_hwnd(hwnd) if hwnd else None
            if root is None:
                root = s.uia.GetRootElement()
            best, best_score = None, None
            for el in s.find_clickable(root, limit=600):
                data = element_data(el)
                if data is None or data["type"] != item.get("type"):
                    continue
                if rid and data["runtime_id"] == rid:
                    best, best_score = el, 0
                    break
                dx = abs(data["center"][0] - item["center"][0])
                dy = abs(data["center"][1] - item["center"][1])
                if dx > 60 or dy > 60:
                    continue
                score = dx + dy
                if data["name_raw"].lower() != \
                        (item.get("name_raw") or "").lower():
                    score += 1000
                if best_score is None or score < best_score:
                    best, best_score = el, score
            if best is None:
                return False
            if item.get("is_field"):
                try:
                    best.SetFocus()
                    return True
                except Exception:
                    return False
            return _try_patterns(best, s.mod)
    except Exception:
        return False
