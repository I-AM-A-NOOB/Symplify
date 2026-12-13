import QtQuick
import RinUI

//: The pointer card for a name's documentation or a diagnostic's message.
//:
//: The card mirrors `vm.hover` / `vm.hoverAt`. The editor's `HoverHandler` feeds it the
//: pointer; a short dwell keeps a sweep across the expression from flashing a
//: series of cards.
//:
//: Unlike the earlier label card, it is interactive: the pointer may cross the
//: gap onto it within `hideDelay` and select/copy its text. Its body is the
//: same `CompletionDocsPane` as the completion document, so the scrollbar,
//: selection colours and wheel/overshoot behaviour cannot drift apart. A
//: pointer hover outranks signature help (which is closed for the hand-off and
//: returns when the pointer leaves), while the completion list stays first.
OverlayPanel {
    id: root

    objectName: "hoverPopup"
    z: 1000

    //: The inner `TextArea` the pointer is over.
    property var editor: null
    //: The QVariantMap from `vm.hover`/`vm.hoverAt`; empty when hidden.
    property var info: ({})
    //: True when `info` is a diagnostic explanation, not a name card.
    readonly property bool isDiagnostic: root.info.kind === "diagnostic"
    //: The completion list owns the pointer's space. Signature help is a
    //: lower-priority caret hint and is closed only for this card's hand-off.
    property bool blocked: false
    //: Emitted when a name was found and the card is about to open; the owner
    //: closes the signature popup before the next event-loop turn.
    signal cardPending()
    //: True while the owner closes the signature popup and the card waits.
    property bool pending: false
    //: The last pointer position, in the editor's coordinates.
    property point pointer: Qt.point(0, 0)
    //: The pointer is still on the editor / on this card. A leave gets a short
    //: grace period so it can cross the gap onto the card and select text.
    property bool editorHovered: false
    property bool cardHovered: false
    //: True once the pointer has actually reached the card. From then on,
    //: leaving the card closes it even if the pointer is still over the editor.
    property bool cardVisited: false
    //: A move/leave armed the hide timer. `editorHovered` alone cannot decide:
    //: the pointer can move inside the editor and still need the stale card to
    //: close, while entering this card must cancel the same timer.
    property bool closeOnMove: false
    //: CompletionDocsPane's item shape: title, optional signature, body. A
    //: diagnostic reuses the same scrollable/selectable surface.
    readonly property var documentItem: root.isDiagnostic
        ? ({
            label: root.info.severity === "warning" ? qsTr("Warning") : qsTr("Error"),
            signature: "",
            documentation: (root.info.message || "")
                + (root.info.hint ? "\n\n" + root.info.hint : ""),
            fixes: root.info.fixes || []
        })
        : ({
            label: root.info.name || "",
            signature: root.info.signature || "",
            documentation: root.info.documentation || "",
            codeText: (root.info.kind === "variable" && root.info.value)
                ? (root.info.name + " = " + root.info.value) : "",
            codeMarkup: (root.info.kind === "variable" && root.info.value)
                ? vm.highlighted(root.info.name + " = " + root.info.value,
                                 Theme.isDark())
                : ""
        })

    //: How long the pointer must rest before the card appears. The desktop
    //: tooltip magnitude: long enough that passing over code shows nothing.
    readonly property int dwellMilliseconds: 350
    //: CompletionPopup's interaction guards: while the document owns focus or
    //: a selection, editor signals and the grace timer are not abandonment.
    readonly property bool docsFocused: docsPane.textFocused
    readonly property bool selecting: docsPane.selecting

    width: 380
    height: Math.min(296, docsPane.implicitHeight + 16)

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

    CompletionDocsPane {
        id: docsPane

        anchors.fill: parent
        anchors.margins: 8
        item: root.documentItem
        onFixRequested: (fix) => {
            if (root.editor && fix) {
                vm.applyCompletion(
                    root.editor, fix.start, fix.end, fix.text,
                    fix.text.length)
                root.close()
            }
        }
        onFixAllRequested: {
            if (root.editor) {
                vm.applyAllQuickFixes(root.editor)
                root.close()
            }
        }
        titleColor: root.isDiagnostic
            ? (root.info.severity === "warning"
                ? Theme.currentTheme.colors.systemCautionColor
                : Theme.currentTheme.colors.systemCriticalColor)
            : Theme.currentTheme.colors.textColor
    }

    Timer {
        id: dwell

        interval: root.dwellMilliseconds
        repeat: false
        onTriggered: root.showAt(root.pointer)
    }

    //: A Popup's hover handlers do not report the pointer reliably once a
    //: child TextEdit/Flickable covers the content, and a cursor crossing a
    //: separate window is worse. Poll the actual screen pointer against the
    //: card's scene rectangle; this is the same coordinate space as QCursor,
    //: so no DPR conversion is guessed.
    Timer {
        id: cursorPoll

        interval: 80
        repeat: true
        running: root.visible && Qt.platform.pluginName !== "offscreen"
        onTriggered: {
            const origin = root.mapToGlobal(0, 0)
            const onCard = vm.cursorInRect(
                origin.x, origin.y, root.width, root.height)
            let onEditor = false
            if (root.editor) {
                const eo = root.editor.mapToGlobal(0, 0)
                onEditor = vm.cursorInRect(
                    eo.x, eo.y, root.editor.width, root.editor.height)
            }
            if (onCard) {
                root.noteCardHovered(true)
            } else {
                if (root.cardHovered)
                    root.noteCardHovered(false)
                // Once the pointer has visited the card, leaving it is a
                // leave-even when it lands back in the editor. The card is no
                // longer what the pointer is over.
                if (root.cardVisited) {
                    root.editorHovered = onEditor
                    root.dwell.stop()
                    root.closeOnMove = true
                    if (!root.hideDelay.running)
                        root.hideDelay.restart()
                } else if (onEditor) {
                    // Moving inside the editor before reaching the card is
                    // not abandonment; the dwell updates or clears the card.
                    root.editorHovered = true
                    root.cardHovered = false
                    root.closeOnMove = false
                    root.hideDelay.stop()
                } else {
                    root.editorHovered = false
                    root.cardHovered = false
                    root.dwell.stop()
                    if (!root.closeOnMove && !root.hideDelay.running) {
                        root.closeOnMove = true
                        root.hideDelay.restart()
                    }
                }
            }
        }
    }

    //: A pointer crossing from the editor to the card briefly leaves both;
    //: the grace period lets it arrive before the card closes. 220 ms is long
    //: enough for that gap and short enough that clicking elsewhere still
    //: dismisses promptly.
    Timer {
        id: hideDelay

        interval: 350
        repeat: false
        onTriggered: {
            if (root.cardHovered)
                return
            if (root.closeOnMove)
                root.dismiss()
        }
    }

    //: Every pointer move restarts the dwell, and a card already shown is
    //: withdrawn: it describes the name the pointer left, not the new one.
    //: ``position`` is in the editor's coordinates.
    //:
    //: A point event at the coordinates already stored is *not* a move. The
    //: window system re-sends a hover move when a window appears under the
    //: pointer — the card itself does — and when activation settles; treating
    //: that as a move closed the card the moment it opened, restarted the
    //: dwell, and produced a 350 ms open/close blink while the pointer rested
    //: on a name. Measured on Windows: every open was followed by one
    //: same-point event and a close.
    function notePointer(position) {
        if (blocked || calculationsBusy)
            return
        editorHovered = true
        cardHovered = false
        hideDelay.stop()
        if (position.x === pointer.x && position.y === pointer.y)
            return
        pointer = position
        // While the pointer is still inside the editor, keep the card. The
        // dwell will either update it for the new name or close it when the
        // pointer is on padding/no name. This is what gives the reader time to
        // travel to the card without racing a 350 ms timer.
        dwell.restart()
    }

    //: The editor's HoverHandler is no longer over this editor. Do not close
    //: immediately: the pointer may be on its way to the card, where selecting
    //: and copying are allowed.
    function leaveEditor() {
        editorHovered = false
        // A dwell armed by the last editor position must not fire after the
        // pointer has left: if that position was padding, it would close the
        // card while the pointer is on its way to the card.
        dwell.stop()
        if (visible || pending) {
            closeOnMove = true
            hideDelay.restart()
        }
    }

    function noteCardHovered(isHovered) {
        cardHovered = isHovered
        if (isHovered) {
            if (closing)
                cancelClose()
            cardVisited = true
            closeOnMove = false
            hideDelay.stop()
            dwell.stop()
        } else if (visible || pending) {
            closeOnMove = true
            hideDelay.restart()
        }
    }

    function dismiss() {
        pending = false
        editorHovered = false
        cardHovered = false
        closeOnMove = false
        cardVisited = false
        hideDelay.stop()
        dwell.stop()
        close()
    }

    //: The dwell's answer: the glyph hit test (``hover.character_at``, behind
    //: ``vm.hoverAt``) names the character, then Python decides whether that
    //: character names something. The decision is Python's because Qt's
    //: ``positionAt`` answers the nearest *caret*, not the glyph — the rules
    //: and the real editor layout are tested there.
    function showAt(position) {
        if (blocked || calculationsBusy || !editor || editor.readOnly) {
            close()
            return
        }
        applyInfo(vm.hoverAt(editor, position.x, position.y))
    }

    //: Show one ``vm.hover`` answer, or close when it names nothing.
    function applyInfo(result) {
        if (calculationsBusy) {
            close()
            return
        }
        const diagnostic = result && result.kind === "diagnostic"
        if (!result || (!result.name && !diagnostic)) {
            // Keep the card's current content while it fades out. Clearing
            // ``info`` here produced an empty transparent card for the 100 ms
            // exit animation when the pointer moved onto padding.
            if (visible) {
                close()
                return
            }
            pending = false
            info = ({})
            close()
            return
        }
        if (closing)
            cancelClose()
        info = result
        if (visible) {
            updatePosition()
            return
        }
        pending = true
        cardPending()
        // Signature help closes on the next binding pass; opening a second
        // QQuickPopup in the same turn is not reliable.
        Qt.callLater(function() {
            if (!pending)
                return
            if (info && (info.name || info.kind === "diagnostic"))
                open()
            else
                pending = false
        })
    }

    //: The card for one text index. Split from `showAt` so the process test can
    //: drive the same `vm.hover` path without depending on font metrics (the
    //: offscreen test platform has no fonts, so `positionAt` cannot be probed).
    function showTextPosition(index) {
        if (blocked || calculationsBusy || !editor || editor.readOnly) {
            close()
            return
        }
        applyInfo(vm.hover(editor.text, index))
    }

    //: The window's rect in this popup's parent coordinates. The card is
    //: taller than a code box (110px) and often wider than it, so clamping to
    //: the box would pin it at the box's top-left corner — on top of the
    //: pointer. A window there sends the editor a hover leave, `dismiss()`
    //: closes the card the moment it opened, and a click is all the reader
    //: ever sees. Same pattern as `CompletionPopup.viewport`.
    function viewport() {
        const anchor = parent
        const win = anchor ? anchor.Window.window : null
        const content = win ? win.contentItem : null
        if (!content)
            return {
                x: 0, y: 0,
                width: parent ? parent.width : 0,
                height: parent ? parent.height : 0
            }
        const origin = content.mapToItem(parent, 0, 0)
        return {
            x: origin.x, y: origin.y,
            width: content.width, height: content.height
        }
    }

    //: Below-right of the pointer, flipped and clamped inside the *window*.
    //: ``parent`` is the CodeScrollArea root or the bare CodeArea.
    function updatePosition() {
        if (!visible || !editor || !parent)
            return
        const area = viewport()
        const point = editor.mapToItem(parent, pointer.x, pointer.y)
        const gap = 14
        const minX = area.x
        const maxX = Math.max(minX, area.x + area.width - width)
        const minY = area.y
        const maxY = Math.max(minY, area.y + area.height - height)
        let x = point.x + gap
        if (x > maxX && point.x - width - gap >= minX)
            x = point.x - width - gap
        let y = point.y + 20
        if (y > maxY && point.y - height - 20 >= minY)
            y = point.y - height - 20
        root.x = Math.max(minX, Math.min(maxX, x))
        root.y = Math.max(minY, Math.min(maxY, y))
    }

    onEditorHoveredChanged: {
        if (!editorHovered && !cardHovered && (visible || pending)) {
            closeOnMove = true
            hideDelay.restart()
        }
    }
    function open() {
        beginOpen()
        pending = false
        closeOnMove = false
        hideDelay.stop()
        updatePosition()
    }

    function close() {
        beginClose()
    }

    onOpened: {
        pending = false
        closeOnMove = false
        hideDelay.stop()
        updatePosition()
    }
    onClosed: {
        pending = false
        editorHovered = false
        cardHovered = false
        cardVisited = false
        closeOnMove = false
        hideDelay.stop()
        info = ({})
        dwell.stop()
    }

    onBlockedChanged: if (blocked && typeof dismiss === "function") dismiss()

    //: Stop the editor's signals before this popup's methods are torn down.
    Component.onDestruction: root.editor = null

    Connections {
        target: root.editor

        //: A click moves the caret, typing changes the text, and a page switch
        //: hides the editor: in each case the card describes the old state.
        //: `typeof` guards the handlers that a destroyed page can still emit
        //: into a popup whose method table is already gone.
        function onTextChanged() {
            if (root.docsFocused || root.selecting || root.cardHovered)
                return
            if (typeof root.dismiss === "function") root.dismiss()
        }
        function onCursorPositionChanged() {
            if (root.docsFocused || root.selecting || root.cardHovered)
                return
            if (typeof root.dismiss === "function") root.dismiss()
        }
        function onActiveFocusChanged() {
            if (root.docsFocused || root.selecting || root.cardHovered)
                return
            if (root.editor && !root.editor.activeFocus
                    && typeof root.dismiss === "function")
                root.dismiss()
        }
        function onVisibleChanged() {
            if (root.editor && !root.editor.visible
                    && typeof root.dismiss === "function")
                root.dismiss()
        }
    }
}
