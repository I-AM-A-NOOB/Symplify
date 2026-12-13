import QtQuick

//: Shared lifecycle and motion for the code-intelligence overlay cards.
//:
//: Each concrete card owns its data, placement, focus policy and content. This
//: base owns the part that must be identical everywhere: reparenting into the
//: window contentItem, detaching on close, the page-lifetime guard, the
//: enter/exit fade+scale, and the "reopen cancels close" rule.
Item {
    id: overlay

    visible: false
    transformOrigin: Item.Center
    property bool animateOverlay: Qt.platform.pluginName !== "offscreen"
    property bool closing: false
    property var homeParent: null
    //: A calculation temporarily hides every card. The highlighter also drops
    //: diagnostic marks while this is true.
    property bool calculationsBusy: calcVM.backendBusy

    signal opened()
    signal closed()

    Connections {
        target: overlay.homeParent

        function onDestruction() {
            overlay.destroy()
        }
    }

    function attachToWindow() {
        const win = parent ? parent.Window.window : null
        if (!win || !win.contentItem || parent === win.contentItem)
            return
        const point = overlay.mapToItem(win.contentItem, 0, 0)
        homeParent = parent
        overlay.parent = win.contentItem
        overlay.x = point.x
        overlay.y = point.y
    }

    function detachFromWindow() {
        const home = homeParent
        homeParent = null
        if (home && overlay.parent !== home)
            overlay.parent = home
    }

    //: True when this call actually opened a hidden card; false when the card
    //: was already visible (a reopen just cancels a pending exit).
    function beginOpen() {
        if (calculationsBusy)
            return false
        closing = false
        if (visible) {
            if (animateOverlay) {
                exitAnimation.stop()
                opacity = 1
                enterAnimation.restart()
                enterScale.restart()
            }
            return false
        }
        attachToWindow()
        visible = true
        if (animateOverlay) {
            opacity = 0
            scale = 0.97
            enterAnimation.restart()
            enterScale.restart()
        }
        return true
    }

    function beginClose() {
        if (!visible)
            return false
        if (!animateOverlay) {
            closing = false
            visible = false
            return true
        }
        closing = true
        exitAnimation.restart()
        return true
    }

    function cancelClose() {
        closing = false
        exitAnimation.stop()
        opacity = 1
        scale = 1
    }

    NumberAnimation {
        id: enterAnimation
        target: overlay
        property: "opacity"
        from: 0
        to: 1
        duration: 120
        easing.type: Easing.OutQuad
    }

    NumberAnimation {
        id: enterScale
        target: overlay
        property: "scale"
        from: 0.97
        to: 1
        duration: 120
        easing.type: Easing.OutQuad
    }

    NumberAnimation {
        id: exitAnimation
        target: overlay
        property: "opacity"
        from: 1
        to: 0
        duration: 100
        easing.type: Easing.InQuad
        onFinished: {
            if (overlay.closing) {
                overlay.closing = false
                overlay.visible = false
            }
        }
    }

    onCalculationsBusyChanged: {
        if (calculationsBusy)
            beginClose()
    }

    onVisibleChanged: {
        if (visible) {
            opened()
        } else {
            closing = false
            opacity = 1
            scale = 1
            detachFromWindow()
            closed()
        }
    }
}
