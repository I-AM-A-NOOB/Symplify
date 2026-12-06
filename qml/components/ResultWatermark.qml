import QtQuick
import QtQuick.Window 2.15
import RinUI

//: The empty-surface watermark, shared by the Calculator and Printing pages.
//:
//: It draws the configured monogram or one rolled LaTeX item in the theme's
//: text ink. The caller owns the rectangle it fills and the emptiness rule;
//: this component only owns the artwork and its fade.
Item {
    id: root

    objectName: "resultWatermark"

    //: True while the caller's surface has nothing to read.
    property bool empty: false

    readonly property bool random:
        settingsVM.resultWatermark === "random"
    //: The random render arrives at the watermark's own fixed size; it is
    //: never blown up to the pane. Only a pool item bigger than the pane
    //: shrinks, and it keeps its aspect while doing so.
    readonly property real randomScale:
        !random
            || calcVM.watermarkWidth <= 0
            || calcVM.watermarkHeight <= 0
        ? 1
        : Math.min(1,
                   width / calcVM.watermarkWidth,
                   height / calcVM.watermarkHeight)

    visible: empty
    //: Both kinds are drawn in the same ink (the theme's text colour), so one
    //: fade here weights them alike.
    opacity: empty ? 0.2 : 0

    Behavior on opacity {
        NumberAnimation { duration: 150; easing.type: Easing.OutQuad }
    }

    Image {
        //: Both kinds are the viewmodel's artwork: the monogram tinted to the
        //: formula ink, or the rolled pool item rendered at a fixed size.
        anchors.centerIn: parent
        width: parent.random
            ? Math.round(calcVM.watermarkWidth * root.randomScale)
            : Math.min(Math.round(parent.width),
                       Math.round(parent.height * 0.6),
                       140)
        height: parent.random
            ? Math.round(calcVM.watermarkHeight * root.randomScale)
            : width
        fillMode: Image.PreserveAspectFit
        smooth: true
        sourceSize: Qt.size(
            Math.round(width * Screen.devicePixelRatio),
            Math.round(height * Screen.devicePixelRatio))
        source: calcVM.watermarkSvgUrl
    }
}
