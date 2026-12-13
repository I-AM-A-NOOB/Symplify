import QtQuick
import RinUI
import RinUI as Rin

//: The selectable, scrollable document pane shared by the completion list and
//: the hover card.
//:
//: In `CompletionPopup` it lives beside the list, not in a second Popup: two
//: visible popups cannot both own focus, so a selectable document in a sibling
//: popup could not be focused while the list was open. `HoverPopup` reuses the
//: same item so selection, copy, the RinUI scrollbar and the wheel/overshoot
//: behaviour cannot drift between the two surfaces.
//:
//: The body is a bare read-only `TextEdit`, not `RinUI.TextArea`: it has no
//: border or background of its own (the popup owns the surface), but keeps the
//: app's selection colours and keyboard copy. The scroll bar is RinUI's own,
//: attached flush to the pane's right edge the same way `PageBody` attaches it.
Item {
    id: root

    property var item: ({})
    //: A key the focused document received. The popup decides whether the list
    //: owns it (Up/Down/PageUp/PageDown/Enter/Tab/Escape) and accepts the event
    //: so the read-only TextEdit does not also move its selection.
    signal keyPressed(var event)
    //: One diagnostic fix the reader chose. The owner applies the replacement
    //: and closes the card; the pane itself owns no editor or viewmodel state.
    signal fixRequested(var fix)
    signal fixAllRequested()
    readonly property var fixes: root.item.fixes || []
    //: True while the reader has the document itself focused (selecting or
    //: copying). The popup uses this to keep a pending automatic refresh from
    //: closing or replacing the list under the pointer.
    readonly property bool textFocused: docsText.activeFocus
    //: True once the pointer has dragged a selection. A drag must be able to
    //: finish even if focus wanders for a moment; the popup treats this like
    //: focus in the document.
    readonly property bool selecting: docsText.selectedText.length > 0
    //: One inset for the document's title, signature and body. The list's rows
    //: use the popup padding (4) plus 6, so both sides start on the same line.
    property int contentInset: 6
    //: Room the RinUI bar needs on the right. Text stops before it while the
    //: bar itself sits on the pane's edge (the attached bar hugs its flickable,
    //: so the flickable must not have a right margin).
    readonly property int scrollBarRoom: 12
    //: How far the wheel may pull the text past either end before it springs
    //: back. The list's own Flickable uses Qt's overshoot; this keeps the same
    //: feel for a document that cannot be dragged (its drags select text).
    readonly property real overscrollLimit: Math.max(24, Math.min(64, height * 0.3))

    implicitWidth: 340
    //: Hover uses this to size its card; CompletionPopup sets an explicit
    //: height for the list, so this only matters outside it. Long documents
    //: stop at the same ceiling and scroll.
    implicitHeight: Math.min(260, scroller.contentHeight)
    //: Diagnostics use the critical/caution ink for their title; the default
    //: is the ordinary text colour for a completion/name document.
    property color titleColor: Theme.currentTheme.colors.textColor

    Flickable {
        id: scroller

        objectName: "completionDocsScroll"
        anchors.fill: parent
        contentWidth: width
        contentHeight: contentColumn.height + root.contentInset * 2
        clip: true
        //: Mouse drags belong to the document's selection, not to a flick.
        //: `interactive: false` also disables Flickable's own wheel handling,
        //: so the WheelHandler below restores it without giving the drag back
        //: to the flickable. The bar is RinUI's, attached to this flickable.
        interactive: false
        boundsBehavior: Flickable.DragAndOvershootBounds

        Rin.ScrollBar.vertical: Rin.ScrollBar {
            id: scrollBar
            objectName: "completionDocsBar"
        }

        //: The wheel's destination before easing. Kept on the flickable so a
        //: burst of wheel events accumulates instead of chasing the animation.
        property real scrollTarget: contentY
        readonly property real maxY: Math.max(0, contentHeight - height)

        //: Smooth wheel movement: the same short, decelerating curve the app's
        //: motion scale uses, rather than Flickable's instant `contentY` step.
        NumberAnimation {
            id: smoothScroll
            target: scroller
            property: "contentY"
            duration: Motion.fast
            easing.type: Easing.OutQuint
        }

        //: Scroll-past and settle back. Qt's own DragAndOvershootBounds does
        //: this for a drag; the document has no drag (it selects), so the wheel
        //: reaches the same spring here.
        SpringAnimation {
            id: bounceBack
            target: scroller
            property: "contentY"
            spring: 2.0
            damping: 0.25
            epsilon: 0.5
        }

        Timer {
            id: settleTimer
            interval: 140
            repeat: false
            onTriggered: root.settle()
        }

        onContentYChanged: {
            // A scrollbar drag or a Flickable clamp writes contentY directly;
            // our own animations must not overwrite the wheel's accumulator.
            if (!smoothScroll.running && !bounceBack.running)
                scrollTarget = contentY
        }

        //: Dragging the thumb is direct manipulation, not a target to ease
        //: toward: stop the wheel animations so they cannot fight the press.
        Connections {
            target: scrollBar

            function onPressedChanged() {
                if (!scrollBar.pressed)
                    return
                smoothScroll.stop()
                bounceBack.stop()
                settleTimer.stop()
                scroller.scrollTarget = scroller.contentY
            }
        }

        //: One wheel notch is 120; the code lines are ~17px high, so 0.6 maps a
        //: notch to ~72px (the distance Flickable itself used in the probe).
        //: Touchpads report pixel deltas, which are already in pixels.
        WheelHandler {
            target: null
            onWheel: (wheel) => {
                const step = wheel.pixelDelta.y !== 0
                    ? wheel.pixelDelta.y
                    : wheel.angleDelta.y * 0.6
                root.scrollBy(step)
            }
        }

        Column {
            id: contentColumn

            x: root.contentInset
            y: root.contentInset
            //: The bar is an overlay: the text width leaves it a lane so a
            //: long line never runs under the thumb.
            width: scroller.width - root.contentInset - root.scrollBarRoom
            spacing: 6

            Text {
                width: parent.width
                text: root.item.label || ""
                font: settingsVM.codeFont
                color: root.titleColor
                elide: Text.ElideRight
            }

            Text {
                width: parent.width
                visible: (root.item.signature || "") !== ""
                text: root.item.signature || ""
                font: settingsVM.codeFont
                color: Theme.currentTheme.colors.primaryColor
                wrapMode: Text.Wrap
            }

            TextEdit {
                id: docsText
                objectName: "completionDocsText"

                width: parent.width
                text: root.item.documentation || ""
                readOnly: true
                selectByMouse: true
                //: A read-only document, not a label that reports a click: the
                //: highlight must survive a focus flicker while the pointer
                //: drags a selection (Qt otherwise wipes it the moment focus
                //: moves), and the copied range should stay visible until the
                //: popup closes. `CopyableLabel` deliberately omits this because
                //: there the highlight outlived the card's current-row state.
                persistentSelection: true
                wrapMode: Text.Wrap
                textFormat: TextEdit.PlainText
                font: settingsVM.codeFont
                color: Theme.currentTheme.colors.textSecondaryColor
                selectionColor: Theme.currentTheme.colors.primaryColor
                selectedTextColor: Theme.currentTheme.colors.textOnAccentColor
                leftPadding: 0
                rightPadding: 0
                topPadding: 0
                bottomPadding: 0

                Keys.onPressed: (event) => root.keyPressed(event)
            }

            //: A variable's value is code, not prose: the hover card passes
            //: markup from `vm.highlighted`, so the expression uses the same
            //: palette and token colours as the editor. Still read-only and
            //: selectable, like the prose above.
            Row {
                visible: root.fixes.length > 0
                width: parent.width
                height: 30
                spacing: 4

                Rin.Button {
                    objectName: "completionFixButton"
                    width: (parent.width - parent.spacing) / 2
                    height: 30
                    flat: true
                    text: qsTr("Fix")
                    onClicked: {
                        if (root.fixes.length > 0)
                            root.fixRequested(root.fixes[0])
                    }
                }

                Rin.Button {
                    objectName: "completionFixAllButton"
                    width: (parent.width - parent.spacing) / 2
                    height: 30
                    flat: true
                    text: qsTr("Fix all")
                    onClicked: root.fixAllRequested()
                }
            }

            TextEdit {
                id: valueText
                objectName: "hoverValueText"

                width: parent.width
                visible: (root.item.codeText || root.item.codeMarkup || "") !== ""
                text: root.item.codeMarkup || root.item.codeText || ""
                textFormat: root.item.codeMarkup ? TextEdit.RichText : TextEdit.PlainText
                readOnly: true
                selectByMouse: true
                persistentSelection: true
                wrapMode: Text.Wrap
                font: settingsVM.codeFont
                color: Theme.currentTheme.colors.textColor
                selectionColor: Theme.currentTheme.colors.primaryColor
                selectedTextColor: Theme.currentTheme.colors.textOnAccentColor
                leftPadding: 0
                rightPadding: 0
                topPadding: 0
                bottomPadding: 0
                Keys.onPressed: (event) => root.keyPressed(event)
            }
        }
    }

    //: Ease toward the wheel's accumulated destination. Past either end the
    //: distance is damped (rubber band), and the settle timer springs it back.
    function scrollBy(step) {
        const max = scroller.maxY
        let target = scroller.scrollTarget - step
        if (target < 0)
            target *= 0.35
        else if (target > max)
            target = max + (target - max) * 0.35
        target = Math.max(-root.overscrollLimit,
                          Math.min(max + root.overscrollLimit, target))
        scroller.scrollTarget = target
        smoothScroll.stop()
        bounceBack.stop()
        smoothScroll.to = target
        smoothScroll.restart()
        settleTimer.restart()
    }

    //: Spring back to the nearest legal edge. A no-op inside the bounds.
    function settle() {
        const target = Math.max(0, Math.min(scroller.maxY, scroller.scrollTarget))
        scroller.scrollTarget = target
        smoothScroll.stop()
        bounceBack.stop()
        if (Math.abs(scroller.contentY - target) < 0.5)
            return
        bounceBack.to = target
        bounceBack.start()
    }

    function resetScroll() {
        settleTimer.stop()
        smoothScroll.stop()
        bounceBack.stop()
        scroller.contentY = 0
        scroller.scrollTarget = 0
    }

    onItemChanged: root.resetScroll()
}
