import QtQuick
import QtQuick.Controls 2.15
import QtQuick.Layouts 2.15
import RinUI
import "../components"

//: A calculator-style workspace for printing an expression as code, markup or text.
//:
//: The left editor mirrors the Calculator input until the user types into it;
//: once occupied, it is the printing page's own expression. Convert evaluates that
//: text in the Compute worker (same scope and parser policy) and prints it,
//: without touching the Calculator's input, history or result. The right side
//: is deliberately borderless: it is a read-only view of the conversion, not
//: another input.
//:
//: There is no on-screen keyboard here. The window is already at its minimum
//: height for two useful panes, and the keyboard is coupled to InputPane's
//: calculator-specific focus/insertion machine; this page is a secondary print
//: surface, not another calculator editor.
Item {
    id: page

    objectName: "printPage"

    //: Match CalculatorPage: the title/actions row uses the header inset (24),
    //: the workspace uses content (16), and the panes reach the bottom edge.
    readonly property int headerInset: Spacing.header
    readonly property int contentInset: Spacing.content

    property string leftText: ""
    property bool leftTouched: false
    property string printedCode: ""
    property string printMessage: ""
    property bool working: false

    readonly property var formats: calcVM.printFormats
    readonly property var codeColors: settingsVM.codeSurface(Theme.isDark())
    readonly property bool canConvert:
        !page.working && page.leftText.trim() !== ""

    //: The pickers are a flat cascade: language, then its versions, then a
    //: language-specific option (Fortran fixed/free).
    property string languageId: "C"
    property string versionId: "C99"
    property string optionId: ""
    property var versionRows: []
    property var optionRows: []
    //: Advanced printer settings survive across conversions on this page.
    property string assignTo: ""
    property var advancedSettings: ({})

    readonly property var languageRows: {
        const rows = page.formats
        const seen = ({})
        const out = []
        for (let i = 0; i < rows.length; i += 1) {
            const language = rows[i].language
            if (!seen[language]) {
                seen[language] = true
                out.push({ id: language, label: language })
            }
        }
        return out
    }

    function versionsFor(language) {
        const rows = page.formats
        const seen = ({})
        const out = []
        for (let i = 0; i < rows.length; i += 1) {
            const row = rows[i]
            if (row.language !== language
                    || !row.version || seen[row.version])
                continue
            seen[row.version] = true
            out.push({ id: row.version, label: row.version })
        }
        return out
    }

    function optionsFor(language, version) {
        const rows = page.formats
        const seen = ({})
        const out = []
        for (let i = 0; i < rows.length; i += 1) {
            const row = rows[i]
            if (row.language !== language || row.version !== version
                    || !row.option || seen[row.option])
                continue
            seen[row.option] = true
            out.push({ id: row.option, label: row.option })
        }
        return out
    }

    function indexOfRow(rows, id) {
        for (let i = 0; i < rows.length; i += 1) {
            if (rows[i].id === id)
                return i
        }
        return -1
    }

    function selectedFormatId() {
        const rows = page.formats
        for (let i = 0; i < rows.length; i += 1) {
            const row = rows[i]
            if (row.language === page.languageId
                    && row.version === page.versionId
                    && row.option === page.optionId)
                return row.id
        }
        return "c99"
    }

    readonly property var currentFormat: {
        const rows = page.formats
        for (let i = 0; i < rows.length; i += 1) {
            const row = rows[i]
            if (row.language === page.languageId
                    && row.version === page.versionId
                    && row.option === page.optionId)
                return row
        }
        return null
    }
    readonly property bool isCode:
        page.currentFormat === null || page.currentFormat.kind === "code"
    readonly property bool isLatex: page.languageId === "LaTeX"
    readonly property bool isUnicode: page.languageId === "Unicode"
    readonly property bool supportsAssignTo:
        page.currentFormat !== null && page.currentFormat.supportsAssignTo
    readonly property bool supportsPrecision:
        page.isCode && page.languageId !== "Maple"
    readonly property bool supportsStrict:
        page.isCode && page.languageId !== "SMT-LIB"
    readonly property bool isPythonFamily:
        page.isCode
            && ["Python", "NumPy", "SciPy", "JAX", "CuPy", "PyTorch", "TensorFlow"]
                .indexOf(page.languageId) >= 0
    readonly property bool isPyTorch:
        page.isCode && page.languageId === "PyTorch"
    readonly property bool isSmt:
        page.isCode && page.languageId === "SMT-LIB"
    readonly property bool isFortran:
        page.isCode && page.languageId === "Fortran"
    readonly property bool supportsContract:
        page.isCode
            && ["Mathematica", "Maple", "SMT-LIB"].indexOf(page.languageId) < 0
    readonly property bool supportsAdvanced:
        page.isFortran || page.supportsAssignTo || page.supportsPrecision
            || page.supportsStrict || page.isPythonFamily || page.supportsContract
            || page.isPyTorch || page.isSmt || page.isLatex || page.isUnicode

    function applyAdvanced(assignTo, settings, optionId) {
        page.assignTo = assignTo
        page.advancedSettings = settings
        if (optionId !== "")
            page.optionId = optionId
        page.clearOutput()
    }

    function syncSelectorRows() {
        page.versionRows = page.versionsFor(page.languageId)
        if (page.indexOfRow(page.versionRows, page.versionId) < 0)
            page.versionId = page.versionRows.length > 0
                ? page.versionRows[0].id : ""
        page.optionRows = page.optionsFor(page.languageId, page.versionId)
        if (page.indexOfRow(page.optionRows, page.optionId) < 0)
            page.optionId = page.optionRows.length > 0
                ? page.optionRows[0].id : ""
        versionCombo.currentIndex =
            page.indexOfRow(page.versionRows, page.versionId)
    }

    function clearOutput() {
        page.printedCode = ""
        page.printMessage = ""
    }

    function chooseLanguage(index) {
        const row = page.languageRows[index]
        if (!row)
            return
        page.languageId = row.id
        page.versionId = ""
        page.optionId = ""
        // Advanced settings are language-specific; do not smuggle an option
        // for one printer into another when the language changes.
        page.assignTo = ""
        page.advancedSettings = ({})
        page.syncSelectorRows()
        page.clearOutput()
    }

    function chooseVersion(index) {
        const row = page.versionRows[index]
        if (!row)
            return
        page.versionId = row.id
        page.optionId = ""
        page.syncSelectorRows()
        page.clearOutput()
    }

    function chooseOption(index) {
        const row = page.optionRows[index]
        if (!row)
            return
        page.optionId = row.id
        page.clearOutput()
    }

    //: Mirror the Calculator input only while this page has not been touched.
    //: Once the user types here, their text owns the field; an empty field is
    //: not silently refilled from the Calculator.
    function syncFromCalculator() {
        if (page.leftTouched)
            return
        const text = calcVM.currentInputText()
        if (page.leftText === text)
            return
        page.leftText = text
        page.printedCode = ""
        page.printMessage = ""
    }

    function convert() {
        const expression = page.leftText.trim()
        if (!expression) {
            expressionEditor.textArea.forceActiveFocus()
            return
        }
        if (page.working)
            return
        page.printedCode = ""
        page.printMessage = ""
        page.working = true
        calcVM.convertExpression(
            expression, page.selectedFormatId(),
            page.supportsAssignTo ? page.assignTo : "",
            page.advancedSettings
        )
        // A refused request (busy/preparing) leaves printBusy false; a
        // synchronous test backend may also have finished inside the call.
        if (!calcVM.printBusy)
            page.working = false
    }

    //: The same editing contract as the Calculator: Clear is an undoable
    //: `remove`, not a document reset, so the cleared expression is the next
    //: Undo step. Undo/Redo are the TextArea's own stacks; the toolbar is only
    //: another way to reach them.
    function clearExpression() {
        const editor = expressionEditor.textArea
        if (!editor || editor.length === 0)
            return
        editor.remove(0, editor.length)
        editor.forceActiveFocus()
    }

    function undoExpression() {
        const editor = expressionEditor.textArea
        if (!editor || !editor.canUndo)
            return
        editor.undo()
        editor.forceActiveFocus()
    }

    function redoExpression() {
        const editor = expressionEditor.textArea
        if (!editor || !editor.canRedo)
            return
        editor.redo()
        editor.forceActiveFocus()
    }

    Component.onCompleted: {
        // Preserve the historical default: C99, source form irrelevant.
        const initial = page.formats.find(function(row) { return row.id === "c99" })
        if (initial) {
            page.languageId = initial.language
            page.versionId = initial.version
            page.optionId = initial.option
        }
        page.syncSelectorRows()
        languageCombo.currentIndex = page.indexOfRow(page.languageRows, page.languageId)
        // Pygments colours the generated output on this page's own document. The
        // initial format matches the picker; `onPrintReady` moves it when a
        // conversion names a different representation.
        vm.attachCodeSyntaxHighlighting(
            codeText.textDocument, page.selectedFormatId(), Theme.isDark())
        // The right pane owns the same empty-state mark as the Calculator;
        // ask for it even when the Calculator currently has a result.
        calcVM.prepareWatermark()
        if (vm.printDraft !== "") {
            // A History "Send result to > Printing" or the previous visit's draft.
            page.leftText = vm.printDraft
            page.leftTouched = true
            page.printedCode = ""
            page.printMessage = ""
        } else {
            page.syncFromCalculator()
        }
    }

    Shortcut {
        sequences: ["Ctrl+Return"]
        enabled: page.visible && page.canConvert
        onActivated: page.convert()
    }

    Connections {
        target: calcVM

        function onInputTextChanged() {
            page.syncFromCalculator()
        }

        function onPrintReady(formatId, source) {
            page.printedCode = source
            page.printMessage = ""
            page.working = false
            // The highlighter is attached when the page is built; the result
            // names the grammar of the selected representation.
            vm.setCodeSyntaxLanguage(codeText, formatId)
        }

        function onPrintFailed(message) {
            page.printedCode = ""
            page.printMessage = message
            page.working = false
        }
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: page.contentInset
        anchors.topMargin: page.headerInset
        anchors.bottomMargin: page.contentInset
        spacing: 14

        //: The page title, its one loud action, then the cascading format
        //: pickers — the same left-to-right order as the Calculator page's
        //: title/Calculate pair.
        RowLayout {
            Layout.fillWidth: true
            Layout.preferredHeight: 44
            Layout.leftMargin: page.headerInset - page.contentInset
            Layout.rightMargin: page.headerInset - page.contentInset
            spacing: 8

            Text {
                objectName: "printTitle"
                text: qsTr("Printing")
                typography: Typography.Subtitle
                color: Theme.currentTheme.colors.textColor
                Layout.alignment: Qt.AlignVCenter
            }

            Button {
                objectName: "printConvertButton"
                highlighted: true
                text: qsTr("Convert")
                icon.name: "ic_fluent_code_20_regular"
                icon.color: Theme.currentTheme.colors.textAccentColor
                Layout.alignment: Qt.AlignVCenter
                Tip { text: qsTr("Convert expression") }
                onClicked: page.convert()
            }

            ComboBox {
                id: languageCombo

                objectName: "printLanguageCombo"
                Layout.preferredWidth: 120
                Layout.alignment: Qt.AlignVCenter
                model: page.languageRows
                textRole: "label"
                enabled: !page.working
                Accessible.name: qsTr("Language")
                onActivated: page.chooseLanguage(index)
            }

            ComboBox {
                id: versionCombo

                objectName: "printVersionCombo"
                Layout.preferredWidth: 90
                Layout.alignment: Qt.AlignVCenter
                model: page.versionRows
                textRole: "label"
                visible: page.versionRows.length > 0
                enabled: !page.working
                Accessible.name: qsTr("Version")
                onActivated: page.chooseVersion(index)
            }

            ToolButton {
                objectName: "printAdvancedButton"
                visible: page.supportsAdvanced
                flat: true
                icon.name: "ic_fluent_settings_20_regular"
                icon.color: Theme.currentTheme.colors.textColor
                Layout.alignment: Qt.AlignVCenter
                Accessible.name: qsTr("Advanced options")
                Tip { text: qsTr("Advanced options") }
                onClicked: optionsDialog.open()
            }

            Item { Layout.fillWidth: true }
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 12

            //: The editable half: its own compact toolbar, then the same code
            //: box the Calculator uses. The toolbar row is the right pane's
            //: header height so the copy action and these actions share a line.
            ColumnLayout {
                Layout.fillWidth: true
                Layout.preferredWidth: 1
                Layout.minimumWidth: 240
                Layout.fillHeight: true
                spacing: 8

                RowLayout {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 32
                    spacing: 6

                    ToolButton {
                        objectName: "printClearButton"
                        flat: true
                        icon.name: "ic_fluent_clear_formatting_20_regular"
                        icon.color: enabled
                            ? Theme.currentTheme.colors.textColor
                            : Theme.currentTheme.colors.textDisabledColor
                        enabled: !page.working
                            && expressionEditor.textArea.length > 0
                        Accessible.name: qsTr("Clear input")
                        Tip { text: qsTr("Clear input") }
                        onClicked: page.clearExpression()
                    }

                    Item { Layout.fillWidth: true }

                    ToolButton {
                        objectName: "printUndoButton"
                        flat: true
                        icon.name: "ic_fluent_arrow_undo_20_regular"
                        icon.color: enabled
                            ? Theme.currentTheme.colors.textColor
                            : Theme.currentTheme.colors.textDisabledColor
                        enabled: !page.working
                            && expressionEditor.textArea.canUndo
                        Accessible.name: qsTr("Undo")
                        Tip { text: qsTr("Undo") }
                        onClicked: page.undoExpression()
                    }

                    ToolButton {
                        objectName: "printRedoButton"
                        flat: true
                        icon.name: "ic_fluent_arrow_redo_20_regular"
                        icon.color: enabled
                            ? Theme.currentTheme.colors.textColor
                            : Theme.currentTheme.colors.textDisabledColor
                        enabled: !page.working
                            && expressionEditor.textArea.canRedo
                        Accessible.name: qsTr("Redo")
                        Tip { text: qsTr("Redo") }
                        onClicked: page.redoExpression()
                    }
                }

                //: The Calculator's editable code box, given the full left half.
                //: The placeholder is the sync contract, not decoration.
                CodeScrollArea {
                    id: expressionEditor

                    objectName: "printExpressionInput"
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    text: page.leftText
                    placeholderText: qsTr("The expression from the Calculator will appear here unless this field has content.")
                    wrapMode: TextEdit.Wrap
                    enabled: !page.working
                    submitOnEnter: false

                    onTextChanged: {
                        if (text === page.leftText)
                            return
                        page.leftText = text
                        // Once the user edits here, the page owns the field --
                        // including an empty field. Do not reinsert the
                        // Calculator expression on a later inputTextChanged
                        // signal.
                        page.leftTouched = true
                        // The draft survives a page switch without touching disk.
                        vm.printDraft = text
                        page.printedCode = ""
                        page.printMessage = ""
                    }
                }
            }

            ColumnLayout {
                Layout.fillWidth: true
                Layout.preferredWidth: 1
                Layout.minimumWidth: 280
                Layout.fillHeight: true
                spacing: 8

                //: The result header follows ResultPane: state on the left,
                //: compact tool buttons on the right. The code itself is
                //: borderless, so this row is the only chrome in the pane.
                RowLayout {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 32
                    spacing: 6

                    ProgressRing {
                        visible: page.working
                        size: 14
                        strokeWidth: 2
                        indeterminate: visible
                    }

                    Text {
                        objectName: "printStatus"
                        text: page.working
                            ? qsTr("Converting…")
                            : page.printMessage !== ""
                                ? qsTr("Failed")
                                : qsTr("Ready")
                        typography: Typography.Caption
                        color: page.printMessage !== ""
                            ? Theme.currentTheme.colors.systemCriticalColor
                            : page.working
                                ? Theme.currentTheme.colors.primaryColor
                                : Theme.currentTheme.colors.textSecondaryColor
                    }

                    Item { Layout.fillWidth: true }

                    ToolButton {
                        objectName: "printCopyButton"
                        flat: true
                        icon.name: "ic_fluent_clipboard_code_20_regular"
                        icon.color: enabled
                            ? Theme.currentTheme.colors.textColor
                            : Theme.currentTheme.colors.textDisabledColor
                        enabled: page.printedCode !== ""
                        Accessible.name: qsTr("Copy code")
                        Tip { text: qsTr("Copy code") }
                        onClicked: vm.copyText(page.printedCode)
                    }
                }

                Item {
                    Layout.fillWidth: true
                    Layout.fillHeight: true

                    ResultWatermark {
                        anchors.fill: parent
                        anchors.topMargin: 12
                        anchors.leftMargin: 24
                        anchors.rightMargin: 24
                        anchors.bottomMargin: 32
                        empty: page.printedCode === ""
                            && page.printMessage === ""
                    }

                    Flickable {
                        id: codeScroll

                        anchors.fill: parent
                        clip: true
                        contentWidth: width
                        contentHeight: codeText.height

                        ScrollBar.vertical: ScrollBar { }

                        TextEdit {
                            id: codeText

                            objectName: "printCode"
                            width: codeScroll.width
                            height: contentHeight
                            readOnly: true
                            selectByMouse: true
                            persistentSelection: true
                            textFormat: TextEdit.PlainText
                            wrapMode: TextEdit.Wrap
                            font: settingsVM.codeFont
                            color: page.codeColors.ink
                                || Theme.currentTheme.colors.textColor
                            selectionColor: Theme.currentTheme.colors.primaryColor
                            text: page.printedCode
                            padding: 0
                        }
                    }

                    Text {
                        anchors.centerIn: parent
                        width: parent.width - 32
                        horizontalAlignment: Text.AlignHCenter
                        wrapMode: Text.WordWrap
                        visible: page.printedCode === ""
                        text: page.working
                            ? qsTr("Converting…")
                            : page.printMessage
                        typography: Typography.Body
                        color: page.printMessage !== ""
                            ? Theme.currentTheme.colors.systemCriticalColor
                            : Theme.currentTheme.colors.textSecondaryColor
                    }
                }
            }
        }
    }

    PrintOptionsDialog {
        id: optionsDialog
        source: page
    }

    WarningDialog {
        source: calcVM
    }
}
