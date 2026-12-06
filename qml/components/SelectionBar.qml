import QtQuick
import RinUI

//: The selected-item accent bar shared by the History card and the completion
//: list.
//:
//: It replaces RinUI's `Indicator` here because that component derives its bar
//: as `currentItemHeight - 23`, a geometry tuned for ~38px table rows: at the
//: completion list's 26px rows it collapses to a 3px stub, and the History card
//: needs a fixed 20px inset around a variable-height card. This bar takes the
//: target height and position directly, and keeps Indicator's enter motion:
//: opacity, height expansion and a y move from the parent's centre.
//:
//: `visible` is the trigger. The caller must toggle *this* item's visibility,
//: not an ancestor's, or `onVisibleChanged` never runs.
//:
//: The animation moves `reveal`, not `height`/`y`: those stay bindings of
//: `barHeight`/`barY`. Animating the geometry directly would let a bar that
//: became visible before its card reached its final height finish at the old
//: target and keep it (the History card grows when its LaTeX arrives), which
//: was the "bar only covers the top half" bug.
Rectangle {
    id: root

    //: Final height of the bar. The enter animation grows to this value.
    property real barHeight: 16
    //: Final y inside the parent. Defaults to vertically centred.
    property real barY: parent ? (parent.height - barHeight) / 2 : 0
    readonly property real startY: parent ? parent.height / 2 : barY

    //: 0 → 1 while the enter animation runs. Kept separate from the geometry
    //: so a `barHeight` change during the animation still reaches the target.
    property real reveal: 1

    width: 3
    radius: 10
    color: Theme.currentTheme.colors.primaryColor
    height: barHeight * reveal
    y: startY + (barY - startY) * reveal
    opacity: reveal

    onVisibleChanged: {
        if (visible)
            startEnter()
    }

    Component.onCompleted: {
        if (visible)
            startEnter()
    }

    function startEnter() {
        reveal = 0
        revealAnimation.restart()
        opacityAnimation.restart()
    }

    //: The height/y share one progress curve, as in Indicator's vertical entry.
    NumberAnimation {
        id: revealAnimation
        target: root
        property: "reveal"
        from: 0
        to: 1
        duration: Utils.animationSpeedMiddle
        easing.type: Easing.OutQuint
    }

    //: Opacity keeps Indicator's shorter, OutQuad entry.
    NumberAnimation {
        id: opacityAnimation
        target: root
        property: "opacity"
        from: 0
        to: 1
        duration: Utils.animationSpeed
        easing.type: Easing.OutQuad
    }
}
