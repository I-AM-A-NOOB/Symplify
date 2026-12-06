import QtQuick
import QtQuick.Controls 2.15
import QtQuick.Layouts 2.15
import RinUI

//: The Printing page's advanced options, kept off the first-level toolbar.
//:
//: Only settings the selected printer actually accepts are shown. The dialog
//: builds a sparse settings object: untouched/default values are omitted, so
//: the worker receives exactly the choices the user made and SymPy keeps its
//: own defaults everywhere else.
Dialog {
    id: root

    //: The Printing page (PrintingPage.qml). It owns the selected format and receives the result.
    property QtObject source: null

    objectName: "printOptionsDialog"
    title: qsTr("Advanced printing options")
    modal: true
    width: 440
    standardButtons: Dialog.Ok | Dialog.Cancel

    // Local controls mirror source state while the dialog is open.
    property string sourceFormId: ""

    contentItem: ColumnLayout {
        spacing: 10

        Text {
            Layout.fillWidth: true
            text: root.title
            typography: Typography.Subtitle
            color: Theme.currentTheme.colors.textColor
        }

        GridLayout {
            Layout.fillWidth: true
            columns: 2
            columnSpacing: 12
            rowSpacing: 8

            Text {
                visible: root.source && root.source.isFortran
                text: qsTr("Source form")
                typography: Typography.Body
                color: Theme.currentTheme.colors.textColor
            }
            ComboBox {
                id: sourceForm
                objectName: "printOptionsSourceForm"
                visible: root.source && root.source.isFortran
                Layout.fillWidth: true
                model: root.source ? root.source.optionRows : []
                textRole: "label"
            }

            Text {
                visible: root.source && root.source.supportsAssignTo
                text: qsTr("Assignment target")
                typography: Typography.Body
                color: Theme.currentTheme.colors.textColor
            }
            TextField {
                id: assignTo
                objectName: "printOptionsAssign"
                visible: root.source && root.source.supportsAssignTo
                Layout.fillWidth: true
                placeholderText: qsTr("Target variable; leave empty for expression only")
            }

            Text {
                visible: root.source && root.source.supportsPrecision
                text: qsTr("Precision")
                typography: Typography.Body
                color: Theme.currentTheme.colors.textColor
            }
            SpinBox {
                id: precision
                objectName: "printOptionsPrecision"
                visible: root.source && root.source.supportsPrecision
                Layout.fillWidth: true
                from: 0
                to: 50
                stepSize: 1
                editable: true
                //: 0 is the printer's own precision (17 for most, 15 for
                //: R/Mathematica, 9 for GLSL). The explicit range is 1..50.
                textFromValue: function(value) {
                    return value === 0 ? qsTr("Default") : String(value)
                }
                valueFromText: function(text) {
                    const t = text.trim()
                    if (t === "" || t === qsTr("Default"))
                        return 0
                    const parsed = parseInt(t)
                    return isNaN(parsed) ? 0 : parsed
                }
            }

            Text {
                visible: root.source && root.source.isLatex
                text: qsTr("LaTeX mode")
                typography: Typography.Body
                color: Theme.currentTheme.colors.textColor
            }
            ComboBox {
                id: latexMode
                objectName: "printOptionsLatexMode"
                visible: root.source && root.source.isLatex
                Layout.fillWidth: true
                textRole: "label"
                model: [
                    { id: "plain", label: qsTr("Plain") },
                    { id: "equation", label: qsTr("Equation") },
                    { id: "inline", label: qsTr("Inline") }
                ]
            }

            Text {
                visible: root.source && root.source.isUnicode
                text: qsTr("Columns")
                typography: Typography.Body
                color: Theme.currentTheme.colors.textColor
            }
            SpinBox {
                id: columns
                objectName: "printOptionsColumns"
                visible: root.source && root.source.isUnicode
                Layout.fillWidth: true
                from: 0
                to: 200
                stepSize: 1
                editable: true
                textFromValue: function(value) {
                    return value === 0 ? qsTr("Default") : String(value)
                }
                valueFromText: function(text) {
                    const t = text.trim()
                    if (t === "" || t === qsTr("Default"))
                        return 0
                    const parsed = parseInt(t)
                    return isNaN(parsed) ? 0 : parsed
                }
            }
        }

        CheckBox {
            id: strict
            objectName: "printOptionsStrict"
            visible: root.source && root.source.supportsStrict
            text: qsTr("Error on unsupported constructs")
        }

        CheckBox {
            id: fullyQualified
            objectName: "printOptionsFullyQualified"
            visible: root.source && root.source.isPythonFamily
            text: qsTr("Use fully qualified module names")
        }

        CheckBox {
            id: contract
            objectName: "printOptionsContract"
            visible: root.source && root.source.supportsContract
            text: qsTr("Contract matrices")
        }

        CheckBox {
            id: requiresGrad
            objectName: "printOptionsRequiresGrad"
            visible: root.source && root.source.isPyTorch
            text: qsTr("Requires gradient")
        }

        TextField {
            id: torchDtype
            objectName: "printOptionsDtype"
            visible: root.source && root.source.isPyTorch
            Layout.fillWidth: true
            placeholderText: qsTr("torch dtype (default torch.float64)")
        }

        CheckBox {
            id: autoAssert
            objectName: "printOptionsAutoAssert"
            visible: root.source && root.source.isSmt
            text: qsTr("Auto assert")
        }

        CheckBox {
            id: autoDeclare
            objectName: "printOptionsAutoDeclare"
            visible: root.source && root.source.isSmt
            text: qsTr("Auto declare")
        }
    }

    onOpened: {
        if (!root.source)
            return
        const settings = root.source.advancedSettings || ({})
        assignTo.text = root.source.assignTo || ""
        precision.value = settings.precision !== undefined
            ? Number(settings.precision) : 0
        strict.checked = settings.strict !== false
        fullyQualified.checked = settings.fully_qualified_modules !== false
        contract.checked = settings.contract !== undefined
            ? settings.contract !== false
            : root.source.isPythonFamily === false
        requiresGrad.checked = settings.requires_grad === true
        torchDtype.text = settings.dtype !== undefined ? String(settings.dtype) : ""
        autoAssert.checked = settings.auto_assert !== false
        autoDeclare.checked = settings.auto_declare !== false
        columns.value = settings.num_columns !== undefined
            ? Number(settings.num_columns) : 0

        let modeIndex = 0
        for (let i = 0; i < latexMode.model.length; i += 1) {
            if (latexMode.model[i].id === settings.mode) {
                modeIndex = i
                break
            }
        }
        latexMode.currentIndex = modeIndex

        root.sourceFormId = root.source.optionId || ""
        const rows = root.source.optionRows || []
        let index = 0
        for (let i = 0; i < rows.length; i += 1) {
            if (rows[i].id === root.sourceFormId) {
                index = i
                break
            }
        }
        sourceForm.currentIndex = rows.length > 0 ? index : -1
    }

    onAccepted: {
        if (!root.source)
            return
        const next = ({})
        if (precision.value > 0)
            next.precision = precision.value
        if (root.source.supportsStrict && !strict.checked)
            next.strict = false
        if (root.source.isPythonFamily && !fullyQualified.checked)
            next.fully_qualified_modules = false
        if (root.source.supportsContract) {
            const defaultContract = root.source.isPythonFamily === false
            if (contract.checked !== defaultContract)
                next.contract = contract.checked
        }
        if (root.source.isPyTorch) {
            if (requiresGrad.checked)
                next.requires_grad = true
            const dtype = torchDtype.text.trim()
            if (dtype !== "")
                next.dtype = dtype
        }
        if (root.source.isSmt) {
            if (!autoAssert.checked)
                next.auto_assert = false
            if (!autoDeclare.checked)
                next.auto_declare = false
        }
        if (root.source.isLatex) {
            const mode = latexMode.model[latexMode.currentIndex]
            if (mode && mode.id !== "plain")
                next.mode = mode.id
        }
        if (root.source.isUnicode && columns.value > 0)
            next.num_columns = columns.value

        const rows = root.source.optionRows || []
        let optionId = root.source.optionId || ""
        if (root.source.isFortran && sourceForm.currentIndex >= 0
                && sourceForm.currentIndex < rows.length)
            optionId = rows[sourceForm.currentIndex].id
        root.source.applyAdvanced(assignTo.text.trim(), next, optionId)
    }
}
