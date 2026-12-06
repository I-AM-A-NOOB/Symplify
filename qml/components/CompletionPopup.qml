import QtQuick
import QtQuick.Controls.Basic as QQC2
import QtQuick.Layouts
import RinUI

//: The completion list for a code editor.
//:
//: It is a `Popup` and not an extra row in the page: the list floats over the
//: page and never takes part in its layout. `editor` is the inner `TextArea`;
//: this item owns the request, the selection and the acceptance, while the
//: editor keeps focus and therefore keeps the caret and the undo stack.
//:
//: Triggering is automatic for typing, but only after the editor has gained
//: focus and a `Qt.callLater` armed it: a page that binds its text while being
//: built must not open a list. Ctrl+Space asks explicitly (including for an
//: empty prefix); Up/Down/PageUp/PageDown move, Enter/Tab accept and Escape
//: closes while the list is open. Everything else is the editor's.
//:
//: When the on-screen keyboard is the source of the text, the caller turns
//: `besideInput` on before inserting. The list then sits to the right of the
//: input box — outside it — instead of under the caret, so it can never cover
//: the keyboard. Physical typing turns it off again.
QQC2.Popup {
    id: root

    objectName: "completionPopup"

    //: The `TextArea` to complete. The page's inner editor, not its wrapper.
    property var editor: null
    //: Off while a caller wants plain typing (currently unused, but a page may
    //: pin it once a Settings switch exists).
    property bool completionsEnabled: true
    //: Place the list outside the input's right edge (on-screen keyboard mode).
    property bool besideInput: false

    //: [{label, insertText, kind, detail, replaceStart, replaceEnd, caretOffset}]
    property var items: []
    property int currentIndex: 0

    //: A keyboard-driven close/accept sets this so the text change that
    //: acceptance itself causes does not immediately reopen the list.
    property bool suppress: false
    //: False until the editor has been focused after construction.
    property bool armed: false
    //: The caret/text the current list was computed for. A caret move with the
    //: text unchanged closes it; text changing means typing and leaves the list
    //: open while the debounce refreshes its rows.
    property int requestedCaret: -1
    property string requestedText: ""

    readonly property int rowHeight: 26
    readonly property int visibleRows: Math.min(items.length, 8)

    //: The ListView's model. Kept in sync row-by-row instead of reassigning
    //: `items` as the model: a model reset resets contentY, which is what made
    //: the list jump back to the top on every keystroke.
    ListModel { id: rowsModel }
    //: The selected-row bar, as a share of the row height. TableView's own
    //: Indicator is ~15px in a ~38px row (≈0.4); the same proportion keeps this
    //: list's 26px rows from getting a 3px stub.
    readonly property real selectionBarRatio: 0.4

    width: 280
    height: visibleRows * rowHeight + topPadding + bottomPadding
    padding: 4
    closePolicy: QQC2.Popup.NoAutoClose
    focus: false
    modal: false
    dim: false

    //: Opaque flyout surface, with the same shadow RinUI's Menu/Popup uses.
    //: `cardColor` is translucent (alpha 0.05 in the dark theme); a completion
    //: list over text needs a solid surface, so this is the acrylic colour the
    //: menus use but without their transparency.
    background: Rectangle {
        id: popupBackground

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

    contentItem: ListView {
        id: list
        objectName: "completionList"

        implicitHeight: root.visibleRows * root.rowHeight
        clip: true
        //: Keep TableView's overscroll/bounce at the ends; StopAtBounds made the
        //: list feel dead when a flick or wheel reached the first/last row.
        boundsBehavior: Flickable.DragAndOvershootBounds
        model: rowsModel
        currentIndex: root.currentIndex

        //: RinUI's TableView update motion: the list enters with a small upward
        //: shift and a fade instead of snapping when the rows change.
        property Animation updateAnimation: ParallelAnimation {
            NumberAnimation {
                target: list
                property: "contentY"
                from: -12
                to: 0
                duration: Utils.animationSpeedMiddle
                easing.type: Easing.OutQuint
            }
            NumberAnimation {
                target: list
                property: "opacity"
                from: 0
                to: 1
                duration: Utils.animationSpeed
                easing.type: Easing.OutQuart
            }
        }

        //: The entry motion belongs to opening, not to every row refresh: a
        //: keystroke must update the list in place instead of replaying the
        //: drop-in and resetting the viewport.
        //: Holding Down/PageDown moves the selection; the viewport follows with
        //: the same easing instead of positionViewAtIndex's instant jump.
        NumberAnimation {
            id: scrollAnimation
            target: list
            property: "contentY"
            duration: Utils.animationSpeedMiddle
            easing.type: Easing.OutQuint
        }

        delegate: QQC2.ItemDelegate {
            id: row
            objectName: "completionRow"

            width: list.width
            height: root.rowHeight
            padding: 0
            leftPadding: 6
            rightPadding: 6
            highlighted: index === root.currentIndex

            //: TableView's selected-row shape: a subtle tertiary fill, the
            //: primary-colour indicator bar, and a secondary fill that fades in.
            background: Item {
                anchors.fill: parent

                Rectangle {
                    id: selectedFill

                    anchors.fill: parent
                    radius: 3
                    color: row.highlighted
                        ? Theme.currentTheme.colors.subtleTertiaryColor
                        : "transparent"
                    Behavior on color {
                        ColorAnimation {
                            duration: Utils.appearanceSpeed
                            easing.type: Easing.InOutQuart
                        }
                    }
                }

                Rectangle {
                    anchors.fill: parent
                    radius: 3
                    color: Theme.currentTheme.colors.subtleSecondaryColor
                    opacity: row.highlighted ? 1 : 0
                    Behavior on opacity {
                        NumberAnimation {
                            duration: Utils.appearanceSpeed
                            easing.type: Easing.InOutQuart
                        }
                    }
                }

                //: Declared after the fills so the accent bar is never covered
                //: by the selected-row tint; its own `visible` drives the entry
                //: animation, so the row fill may stay present.
                SelectionBar {
                    objectName: "selectionBar"
                    visible: row.highlighted
                    barHeight: Math.max(4, root.rowHeight
                                         * root.selectionBarRatio)
                }
            }

            contentItem: RowLayout {
                spacing: 6

                Icon {
                    name: root.iconName(model.kind)
                    size: 16
                    color: root.kindColor(model.kind)
                    Layout.alignment: Qt.AlignVCenter
                }

                Text {
                    text: model.label
                    font: settingsVM.codeFont
                    color: Theme.currentTheme.colors.textColor
                    elide: Text.ElideRight
                    Layout.fillWidth: true
                }

                Text {
                    visible: model.detail !== ""
                    text: model.detail
                    font: settingsVM.codeFont
                    color: Theme.currentTheme.colors.textSecondaryColor
                    elide: Text.ElideRight
                }
            }

            onClicked: root.accept(index)
        }
    }

    //: Act only after the page's own construction/focus pass. A text binding
    //: set during `Component.onCompleted` is not a user edit.
    Component.onCompleted: Qt.callLater(function() {
        root.armed = root.editor !== null && root.editor.activeFocus
    })

    Timer {
        id: debounce
        interval: 90
        repeat: false
        onTriggered: root.request(false)
    }

    Connections {
        target: root.editor

        function onTextChanged() {
            if (root.suppress) {
                root.suppress = false
                return
            }
            if (!root.armed || !root.editor
                    || !root.editor.activeFocus || root.editor.readOnly
                    || root.editor.selectionStart !== root.editor.selectionEnd) {
                root.close()
                return
            }
            debounce.restart()
        }

        function onCursorPositionChanged() {
            if (!root.visible)
                return
            // Typing changes the text first and moves the caret with it; that
            // must not close/reopen the list on every character. A caret move
            // with the same text (click, arrows) is a navigation and closes it.
            if (root.editor.text !== root.requestedText) {
                root.updatePosition()
                return
            }
            if (root.editor.cursorPosition !== root.requestedCaret) {
                root.close()
                return
            }
            root.updatePosition()
        }

        function onActiveFocusChanged() {
            if (!root.editor.activeFocus) {
                root.close()
                root.armed = false
                root.besideInput = false
            } else {
                root.armed = true
            }
        }
    }

    onOpened: {
        root.updatePosition()
        list.updateAnimation.restart()
    }
    onClosed: {
        items = []
        rowsModel.clear()
        currentIndex = 0
        requestedCaret = -1
        requestedText = ""
    }
    onItemsChanged: Qt.callLater(root.updatePosition)
    onHeightChanged: Qt.callLater(root.updatePosition)
    onBesideInputChanged: Qt.callLater(root.updatePosition)

    //: The VSCode-like category marks: braces for a variable, a formula for a
    //: function, a number symbol for a constant.
    function iconName(kind) {
        if (kind === "variable")
            return "ic_fluent_braces_variable_20_regular"
        if (kind === "constant")
            return "ic_fluent_number_symbol_20_regular"
        return "ic_fluent_math_formula_20_regular"
    }

    function kindColor(kind) {
        if (kind === "variable")
            return Theme.currentTheme.colors.textAccentColor
        if (kind === "constant")
            return Theme.currentTheme.colors.textSecondaryColor
        return Theme.currentTheme.colors.primaryColor
    }

    //: Ask for a list at the current caret. `force` is the Ctrl+Space path:
    //: an empty prefix then offers the whole vocabulary instead of closing.
    function request(force) {
        if (!completionsEnabled || !editor || editor.readOnly) {
            close()
            return
        }
        // Ctrl+Space is explicit (and the only way to list an empty prefix);
        // automatic triggers still require the editor to own the focus.
        if (!force && !editor.activeFocus) {
            close()
            return
        }
        if (editor.selectionStart !== editor.selectionEnd) {
            close()
            return
        }
        const rows = vm.completions(editor.text, editor.cursorPosition, !!force)
        if (!rows || rows.length === 0) {
            close()
            return
        }
        const previousLabel = items.length > 0 && currentIndex < items.length
            ? items[currentIndex].label : ""
        const wasVisible = visible
        items = rows
        // Update the ListModel in place: rows change, contentY and the delegates
        // do not reset.
        syncRows(rows)
        // Keep the reader's selection when that name is still offered; a refresh
        // from typing should not throw the current row back to the top.
        const preserved = previousLabel !== ""
            ? rows.findIndex(row => row.label === previousLabel) : -1
        currentIndex = preserved >= 0 ? preserved : 0
        requestedCaret = editor.cursorPosition
        requestedText = editor.text
        if (!wasVisible) {
            open()
        } else {
            // A held key's scroll animation belongs to the old row set; stop it
            // and re-establish visibility for the row the refresh selected.
            scrollAnimation.stop()
            Qt.callLater(root.ensureVisible)
        }
        updatePosition()
        Qt.callLater(updatePosition)
    }

    //: Bring `rowsModel` to `rows` without a model reset. Updating in place is
    //: what keeps the viewport still while a prefix is refined.
    function syncRows(rows) {
        for (let i = 0; i < rows.length; i += 1) {
            if (i < rowsModel.count)
                rowsModel.set(i, rows[i])
            else
                rowsModel.append(rows[i])
        }
        while (rowsModel.count > rows.length)
            rowsModel.remove(rowsModel.count - 1)
    }

    function move(delta) {
        if (items.length === 0)
            return
        currentIndex = Math.max(0, Math.min(items.length - 1,
                                            currentIndex + delta))
        ensureVisible()
    }

    //: Keep the current row in view without the ListView's instant contentY
    //: jump. Re-starting the animation on every auto-repeat keeps the viewport
    //: chasing the selection smoothly while a key is held.
    function ensureVisible() {
        if (!visible || items.length === 0)
            return
        const top = list.contentY
        const bottom = top + list.height
        const rowTop = currentIndex * rowHeight
        let target = top
        if (rowTop < top)
            target = rowTop
        else if (rowTop + rowHeight > bottom)
            target = rowTop + rowHeight - list.height
        const maximum = Math.max(0, list.contentHeight - list.height)
        target = Math.max(0, Math.min(target, maximum))
        if (Math.abs(target - top) < 0.5)
            return
        scrollAnimation.stop()
        scrollAnimation.to = target
        scrollAnimation.restart()
    }

    function accept(index) {
        if (!editor || index < 0 || index >= items.length)
            return
        const item = items[index]
        suppress = true
        close()
        vm.applyCompletion(editor, item.replaceStart, item.replaceEnd,
                           item.insertText, item.caretOffset)
        // A candidate that happens to equal the token may not emit textChanged;
        // release the suppression on the next turn either way.
        Qt.callLater(function() { root.suppress = false })
    }

    //: True when the key belonged to the list. The editor calls this before its
    //: own editing mechanics, so Enter/Tab accept instead of submitting/indenting.
    function handleKey(event) {
        // A physical key is not the on-screen keyboard: the next automatic list
        // belongs under the caret again.
        besideInput = false
        if (event.key === Qt.Key_Space
                && (event.modifiers & Qt.ControlModifier)) {
            if (editor && !editor.readOnly)
                request(true)
            return true
        }
        if (!visible)
            return false
        if (event.key === Qt.Key_Down) {
            move(1)
            return true
        }
        if (event.key === Qt.Key_Up) {
            move(-1)
            return true
        }
        if (event.key === Qt.Key_PageDown) {
            move(8)
            return true
        }
        if (event.key === Qt.Key_PageUp) {
            move(-8)
            return true
        }
        if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) {
            accept(currentIndex)
            return true
        }
        if (event.key === Qt.Key_Tab) {
            if (!(event.modifiers & Qt.ShiftModifier)) {
                accept(currentIndex)
                return true
            }
            return false
        }
        if (event.key === Qt.Key_Escape) {
            close()
            return true
        }
        return false
    }

    //: Under the caret by default; to the right of the input box (outside it)
    //: in on-screen-keyboard mode. `parent` is what x/y are relative to: the
    //: CodeScrollArea root or the bare CodeArea itself.
    function updatePosition() {
        if (!visible || !editor || !parent)
            return
        if (besideInput) {
            const origin = editor.mapToItem(parent, 0, 0)
            root.x = parent.width + 6
            root.y = Math.max(0, origin.y)
            return
        }
        const rect = editor.cursorRectangle
        const point = editor.mapToItem(parent, rect.x, rect.y)
        const gap = 2
        const caretBottom = point.y + Math.max(rect.height, 14)
        let y = caretBottom + gap
        if (y + height > parent.height && point.y - height - gap >= 0)
            y = point.y - height - gap
        root.x = Math.max(0, Math.min(parent.width - width, point.x))
        root.y = y
    }
}
