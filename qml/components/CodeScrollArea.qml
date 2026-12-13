import QtQuick
import QtQuick.Controls.Basic as QQC2
import RinUI

//: The scrollable code box used by the Calculator's Code mode and the Variables
//: expression field.
//:
//: It is the Code input's construction, not a TextArea with a copied set of
//: properties: a `ScrollView` owns a `TextArea` (the only text item with a
//: `textDocument` for the highlighter), and that inner area keeps Qt's top text
//: alignment. `CodeInputLook` supplies the shared code font, ink, placeholder
//: and insets; `CodeSurface` supplies the code-theme frame; `CodeContextMenu`
//: is the same right-click menu every code input uses.
Item {
    id: root

    implicitHeight: 110

    //: The caller owns what Enter and an empty-field Backspace mean. Code mode
    //: leaves both off (Enter inserts a newline); Assign and Variables opt in.
    property bool submitOnEnter: false
    property bool emptyBackspaceJumps: false
    //: The editing mechanics: pair/skip brackets and quotes, delete an empty
    //: pair, Tab/Shift+Tab indent. Enter auto-indents only when the caller has
    //: not given Enter a meaning (`!submitOnEnter`).
    property bool editingMechanics: true
    //: Set by a caller while it wants events from a just-finished jump ignored.
    property bool autoRepeatBlocked: false
    //: True only while the component is being destroyed: the hints' methods
    //: are gone then, so their callers must stop signalling into them.
    property bool tearingDown: false
    signal submitRequested()
    signal emptyBackspacePressed(bool autoRepeat)
    signal nonAutoRepeatPressed()

    //: The useful surface: callers keep binding text/placeholder/wrapping and
    //: reach the inner editor for keys and focus.
    property alias text: input.text
    property alias placeholderText: input.placeholderText
    property alias textFormat: input.textFormat
    property alias wrapMode: input.wrapMode
    property alias readOnly: input.readOnly
    property alias textArea: input

    //: The on-screen keyboard inserts through `TextArea.insert`, not a key
    //: event, so the list cannot tell where the text came from. Its caller says
    //: so before the edit: the next list sits outside the box, to the right,
    //: instead of under the caret where it would cover the keyboard.
    function noteVirtualKeyboardInput() {
        completion.besideInput = true
        completion.armed = true
        signatureHint.besideInput = true
    }

    //: What this key would edit, or "" to leave it to the control. A character
    //: key is only interesting when it is one of the brackets/quotes; Tab and
    //: Shift+Tab always are. Return auto-indents only in a field that has not
    //: given Return a meaning.
    function editingAction(event) {
        if (!root.editingMechanics || root.readOnly)
            return ""
        if (event.modifiers & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier))
            return ""
        if (event.key === Qt.Key_Backspace)
            return "backspace"
        if (event.key === Qt.Key_Backtab
                || (event.key === Qt.Key_Tab && (event.modifiers & Qt.ShiftModifier)))
            return "outdent"
        if (event.key === Qt.Key_Tab)
            return "tab"
        if (!root.submitOnEnter
                && (event.key === Qt.Key_Return || event.key === Qt.Key_Enter))
            return "return"
        const ch = event.text
        if (ch.length === 1
                && ("()[]{}".indexOf(ch) >= 0 || ch === "'" || ch === '"'))
            return ch
        return ""
    }

    //: The edit is applied by the viewmodel on the editor's own document, in one
    //: undo block (QML's remove+insert would be two). A false answer means the
    //: key is the control's and must not be consumed.
    function applyEditing(action) {
        return vm.editCode(input, input.selectionStart,
                           input.selectionEnd, action)
    }

    CodeInputLook { id: look }

    QQC2.ScrollView {
        id: area
        anchors.fill: parent
        implicitWidth: 200
        implicitHeight: root.implicitHeight
        clip: true
        //: A code box wraps; it is not a horizontal scroller. The stock
        //: ScrollView gives its TextArea the *outer* width, so a vertical bar
        //: (or a long unbroken token) can make contentWidth exceed availableWidth
        //: and draw a second bar over the text. Pin the content to the width the
        //: viewport actually has and drop the horizontal bar outright.
        contentWidth: availableWidth
        QQC2.ScrollBar.horizontal.policy: QQC2.ScrollBar.AlwaysOff
        background: CodeSurface {
            focused: input.activeFocus
        }

        QQC2.TextArea {
            id: input

            //: The inner text item, for a harness that needs the editor behind
            //: the wrapper's aliases (Python cannot convert the alias value).
            objectName: "codeTextArea"
            width: area.availableWidth
            textFormat: TextEdit.PlainText
            wrapMode: TextEdit.Wrap
            leftPadding: 8
            rightPadding: 8
            topPadding: 6
            bottomPadding: 6
            background: null
            color: look.ink
            placeholderTextColor: look.placeholder
            font: look.font
            verticalAlignment: Text.AlignTop

            //: These must live on the inner TextArea. Attaching Keys from the
            //: caller through the `textArea` alias compiled but never fired for
            //: Backspace (the text control owns the event); the editor's own
            //: handler sees it before the text control consumes it.
            Keys.onPressed: (event) => {
                if (root.tearingDown)
                    return
                //: A key is a user edit, not a page binding: arm the popup here
                //: rather than trusting the one-shot startup `Qt.callLater`.
                //: On a cold (recompiled) first launch that callback can run
                //: before focus lands, leaving automatic completion disabled.
                if (!root.readOnly)
                    completion.armed = true
                if (event.isAutoRepeat && root.autoRepeatBlocked) {
                    event.accepted = true
                    return
                }
                if (!event.isAutoRepeat)
                    root.nonAutoRepeatPressed()
                // A physical key is not the on-screen keyboard: place both
                // hints under the caret again.
                signatureHint.besideInput = false
                if (typeof hoverHint.dismiss === "function")
                    hoverHint.dismiss()
                // Ctrl+. is the keyboard door to the first local quick fix.
                if (event.key === Qt.Key_Period
                        && (event.modifiers & Qt.ControlModifier)
                        && vm.applyQuickFixAt(input)) {
                    event.accepted = true
                    return
                }
                // The list owns Up/Down/Enter/Tab/Escape while it is open, and
                // Ctrl+Space opens it; only then do the editing mechanics run.
                if (completion.handleKey(event)) {
                    event.accepted = true
                    return
                }
                if (signatureHint.handleKey(event)) {
                    event.accepted = true
                    return
                }
                const action = root.editingAction(event)
                if (action.length > 0 && root.applyEditing(action)) {
                    event.accepted = true
                    return
                }
                if (root.submitOnEnter
                        && (event.key === Qt.Key_Return || event.key === Qt.Key_Enter)) {
                    event.accepted = true
                    root.submitRequested()
                } else if (root.emptyBackspaceJumps
                           && event.key === Qt.Key_Backspace
                           && cursorPosition === 0
                           && length === 0) {
                    event.accepted = true
                    root.emptyBackspacePressed(event.isAutoRepeat)
                }
            }

            //: The documentation card follows the pointer. The handler is
            //: passive, so selection, the context menu and the caret keep
            //: working; `point.position` is in this editor's coordinates.
            HoverHandler {
                id: hover

                onHoveredChanged: {
                    if (hovered) {
                        if (typeof hoverHint.notePointer === "function")
                            hoverHint.notePointer(point.position)
                    } else if (typeof hoverHint.leaveEditor === "function") {
                        hoverHint.leaveEditor()
                    }
                }
                onPointChanged: if (hovered
                                    && typeof hoverHint.notePointer === "function")
                                    hoverHint.notePointer(point.position)
            }
        }
    }

    CodeContextMenu {
        editor: input
        anchors.fill: parent
    }

    //: The list floats in the window, not inside this box: a 110px input pane
    //: is shorter than eight rows, and clipping the candidates would make the
    //: keyboard unreachable while it is open.
    CompletionPopup {
        id: completion
        editor: input
    }

    SignaturePopup {
        id: signatureHint
        editor: input
        blocked: completion.visible || hoverHint.pending || hoverHint.visible
    }

    HoverPopup {
        id: hoverHint
        editor: input
        blocked: completion.visible
        onCardPending: {
            completion.close()
            signatureHint.close()
        }
    }


    //: The active bracket pair follows the caret, and clears when this editor
    //: loses focus — two panes must not both claim to be the active one.
    Connections {
        target: input

        function onCursorPositionChanged() {
            vm.refreshBracketMatch(input)
        }

        function onActiveFocusChanged() {
            vm.refreshBracketMatch(input)
        }
    }

    Component.onDestruction: {
        root.tearingDown = true
        hover.enabled = false
    }

    Component.onCompleted: {
        vm.attachCodeHighlighting(input.textDocument, Theme.isDark())
        // The editor may already hold the caret (Code mode focuses at start-up)
        // and the focus signal ran before the highlighter was registered.
        vm.refreshBracketMatch(input)
    }
}
