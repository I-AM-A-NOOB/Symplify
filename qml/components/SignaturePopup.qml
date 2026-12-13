import QtQuick
import RinUI

//: The function signature hint for a code editor. It is a window-overlay Item;
//: the editor keeps the caret and undo stack until the reader clicks the
//: read-only TextEdit to select/copy the hint. The active parameter is bold in
//: the static HTML; the Python side escapes every parameter, so a default value
//: containing `<` cannot become markup.
//:
//: It is blocked while the completion list is open, and yields to the pointer's
//: hover card (an explicit request for the name). On-screen-keyboard edits place
//: it beside the input, like the completion list, instead of over the keys.
//: Opening/closing uses the shared 120/100 ms overlay animation; offscreen tests
//: keep the immediate open/close path.
OverlayPanel {
    id: root

    objectName: "signaturePopup"
    z: 1001

    //: The inner `TextArea` the hint describes.
    property var editor: null
    //: The QVariantMap from `vm.signatureHelp`; empty when hidden.
    property var signature: ({})
    //: Place outside the input's right edge (on-screen keyboard mode).
    property bool besideInput: false
    //: Completion, or the pointer's hover card, owns the same space.
    property bool blocked: false
    //: Do not open on construction; only after the editor has focus.
    property bool armed: false

    width: 380
    height: contentText.contentHeight + 16

    Rectangle {
        id: popupBackground

        anchors.fill: parent
        color: Theme.currentTheme.colors.backgroundAcrylicColor
        border.color: Theme.currentTheme.colors.flyoutBorderColor
        border.width: Theme.currentTheme.appearance.borderWidth
        radius: Theme.currentTheme.appearance.windowRadius

        layer.enabled: true
        layer.effect: Shadow {
            style: "flyout"
            source: popupBackground
        }
    }

    TextEdit {
        id: contentText
        objectName: "signatureText"

        anchors.fill: parent
        anchors.margins: 8
        text: root.signature.html || ""
        textFormat: TextEdit.RichText
        readOnly: true
        selectByMouse: true
        persistentSelection: true
        wrapMode: TextEdit.Wrap
        font: settingsVM.codeFont
        color: Theme.currentTheme.colors.textColor
        selectionColor: Theme.currentTheme.colors.primaryColor
        selectedTextColor: Theme.currentTheme.colors.textOnAccentColor
        leftPadding: 0
        rightPadding: 0
        topPadding: 0
        bottomPadding: 0

        Keys.onEscapePressed: {
            root.close()
        }
    }

    readonly property bool textFocused: contentText.activeFocus
    readonly property bool selecting: contentText.selectedText.length > 0

    Component.onCompleted: Qt.callLater(function() {
        root.armed = root.editor ? root.editor.activeFocus : false
    })

    //: Disconnect the editor's signals before the QML method table goes away;
    //: a page switch destroys this popup and the editor together.
    Component.onDestruction: root.editor = null

    Connections {
        target: root.editor

        function onTextChanged() {
            if (typeof root.refresh === "function")
                root.refresh(false)
        }

        function onCursorPositionChanged() {
            if (typeof root.refresh === "function")
                root.refresh(false)
        }

        function onActiveFocusChanged() {
            if (!root.editor)
                return
            if (root.editor.activeFocus) {
                root.armed = true
                return
            }
            // The selection TextEdit takes focus on a click. Decide after the
            // focus transition has settled, not between the two items.
            Qt.callLater(function() {
                if (!root.editor || root.editor.activeFocus
                        || root.textFocused || root.selecting)
                    return
                root.close()
                root.armed = false
                root.besideInput = false
            })
        }
    }

    function open() {
        beginOpen()
        updatePosition()
    }

    function close() {
        beginClose()
    }

    onOpened: updatePosition()
    onClosed: signature = ({})

    onSignatureChanged: Qt.callLater(root.updatePosition)
    onHeightChanged: Qt.callLater(root.updatePosition)
    onBesideInputChanged: Qt.callLater(root.updatePosition)
    onBlockedChanged: {
        if (blocked)
            close()
        else
            refresh(false)
    }

    //: True when the key closed the hint. The editor calls this after the
    //: completion list's handler; Escape dismisses the hint without touching
    //: the text.
    function handleKey(event) {
        if (!visible || event.key !== Qt.Key_Escape)
            return false
        close()
        return true
    }

    //: Recompute the hint at the caret. `force` is for the test harness and the
    //: unblock path; normal edits still require an armed, focused editor.
    function refresh(force) {
        if (calculationsBusy || !editor || editor.readOnly || blocked) {
            close()
            return
        }
        if (!force && !armed) {
            close()
            return
        }
        const info = vm.signatureHelp(editor.text, editor.cursorPosition)
        if (!info || !info.html) {
            close()
            return
        }
        signature = info
        if (!visible)
            open()
        updatePosition()
        Qt.callLater(updatePosition)
    }

    //: Under the caret by default; beside the input when the on-screen keyboard
    //: supplied the text. `parent` is the CodeScrollArea root or the CodeArea.
    function updatePosition() {
        if (!visible || !editor || !parent)
            return
        if (besideInput) {
            const origin = editor.mapToItem(parent, 0, 0)
            const home = homeParent || parent
            root.x = home.mapToItem(parent, home.width, 0).x + 6
            root.y = Math.max(0, origin.y)
            return
        }
        const rect = editor.cursorRectangle
        const point = editor.mapToItem(parent, rect.x, rect.y)
        const gap = 2
        let y = point.y + Math.max(rect.height, 14) + gap
        if (y + height > parent.height && point.y - height - gap >= 0)
            y = point.y - height - gap
        root.x = Math.max(0, Math.min(parent.width - width, point.x))
        root.y = y
    }
}
