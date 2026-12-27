import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs
import QtQuick.Layouts

ApplicationWindow {
    id: win
    width: 1100; height: 700
    minimumWidth: 760; minimumHeight: 480
    visible: true
    title: "BernEMU"
    color: "#14151f"

    readonly property color panel: "#1e202e"
    readonly property color accent: "#f2b84b"
    readonly property color ink: "#f1f1f5"
    readonly property color soft: "#a9acbf"
    readonly property var current: backend.systems.find(s => s.id === backend.system) || null
    property int page: 0    // 0 = jeux, 1 = aide

    component Btn: Button {
        id: b
        property bool primary: false
        font.pixelSize: 15
        padding: 10; leftPadding: 16; rightPadding: 16
        contentItem: Text {
            text: b.text; font: b.font
            color: b.primary ? "#1b1d2b" : win.ink
            opacity: b.enabled ? 1 : 0.5
            horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter
        }
        background: Rectangle {
            radius: 8
            color: b.primary ? win.accent : (b.hovered ? "#3a3d54" : "#2b2e42")
            opacity: b.enabled ? 1 : 0.5
            border.width: b.activeFocus ? 2 : 0; border.color: "white"
        }
        Keys.onReturnPressed: clicked()
        Keys.onEnterPressed: clicked()
    }

    FolderDialog {
        id: folderDialog
        title: "Choisis le dossier de tes ROMs"
        onAccepted: backend.importFolder(selectedFolder)
    }

    Dialog {
        id: info
        property alias body: infoText.text
        anchors.centerIn: parent
        width: Math.min(560, win.width - 60)
        modal: true
        padding: 22
        background: Rectangle { color: win.panel; radius: 12; border.color: "#3a3d54" }
        header: Text {
            text: info.title; color: win.ink; font.pixelSize: 20; font.bold: true
            leftPadding: 22; topPadding: 20; wrapMode: Text.Wrap
        }
        contentItem: TextEdit {
            id: infoText
            color: win.soft; font.pixelSize: 15; wrapMode: TextEdit.Wrap
            textFormat: TextEdit.PlainText
            readOnly: true; selectByMouse: true
            selectionColor: win.accent; selectedTextColor: "#1b1d2b"
        }
        footer: Item {
            implicitHeight: 62
            Btn { id: okBtn; text: "OK"; primary: true; onClicked: info.close()
                  anchors.right: parent.right; anchors.rightMargin: 22 }
            Btn { id: copyBtn; text: "Copier"
                  anchors.right: okBtn.left; anchors.rightMargin: 10
                  onClicked: { infoText.selectAll(); infoText.copy(); infoText.deselect(); text = "Copié" } }
        }
        onOpened: { copyBtn.text = "Copier"; okBtn.forceActiveFocus() }
    }
    // Choix du disque, pour les jeux PS1 qui en ont plusieurs
    Dialog {
        id: discDialog
        property var game: null
        property bool resumable: false
        function show(g) { game = g; resumable = backend.canResume(g.id); open() }
        function start(disc, resume) { close(); backend.playDisc(game.id, disc, resume) }
        anchors.centerIn: parent
        width: Math.min(600, win.width - 60)
        modal: true
        padding: 22
        background: Rectangle { color: win.panel; radius: 12; border.color: "#3a3d54" }
        header: Text {
            text: discDialog.game ? discDialog.game.title : ""
            color: win.ink; font.pixelSize: 20; font.bold: true; textFormat: Text.PlainText
            leftPadding: 22; rightPadding: 22; topPadding: 20; wrapMode: Text.Wrap
        }
        contentItem: ColumnLayout {
            spacing: 10
            Text {
                Layout.fillWidth: true; wrapMode: Text.Wrap; color: win.soft; font.pixelSize: 15
                text: discDialog.resumable
                    ? "« Continuer » reprend ta partie là où tu l'as quittée, avec le disque choisi. Utilise-le quand le jeu demande un autre disque."
                    : "Quand le jeu demande un autre disque, quitte-le avec Échap et reviens ici : tu pourras continuer ta partie avec le disque suivant."
            }
            Repeater {
                model: discDialog.game ? discDialog.game.discs : 0
                RowLayout {
                    id: discRow
                    required property int index
                    readonly property bool last: discDialog.game !== null && index === discDialog.game.disc
                    spacing: 10
                    Text { text: "Disque " + (discRow.index + 1) + (discRow.last ? " (dernier utilisé)" : "")
                           color: win.ink; font.pixelSize: 16; Layout.fillWidth: true }
                    Btn { text: "Démarrer"; onClicked: discDialog.start(discRow.index, false) }
                    Btn { text: "Continuer"; primary: true; visible: discDialog.resumable
                          onClicked: discDialog.start(discRow.index, true) }
                }
            }
        }
        footer: Item {
            implicitHeight: 62
            Btn { text: "Annuler"; onClicked: discDialog.close()
                  anchors.right: parent.right; anchors.rightMargin: 22 }
        }
    }
    Connections {
        target: backend
        function onMessage(title, text) { info.title = title; info.body = text; info.open() }
    }

    RowLayout {
        anchors.fill: parent
        spacing: 0

        // Consoles
        Rectangle {
            Layout.preferredWidth: 260; Layout.fillHeight: true
            color: win.panel
            ColumnLayout {
                anchors.fill: parent; anchors.margins: 14; spacing: 10
                RowLayout {
                    spacing: 10
                    Image { source: "../data/bernemu.png"; sourceSize.width: 40; sourceSize.height: 40 }
                    Text { text: "BernEMU"; color: win.ink; font.pixelSize: 24; font.bold: true }
                }
                ListView {
                    id: consoles
                    Layout.fillWidth: true; Layout.fillHeight: true
                    clip: true; spacing: 2
                    model: [{ id: "", name: "Tous les jeux", state: "ready",
                              count: backend.systems.reduce((n, s) => n + s.count, 0) }].concat(backend.systems)
                    ScrollBar.vertical: ScrollBar {}
                    delegate: ItemDelegate {
                        id: row
                        required property var modelData
                        width: consoles.width; height: 38
                        onClicked: { win.page = 0; backend.showSystem(modelData.id) }
                        Keys.onReturnPressed: clicked()
                        background: Rectangle {
                            radius: 8
                            color: win.page === 0 && backend.system === row.modelData.id ? "#363a55"
                                 : row.hovered ? "#282b3d" : "transparent"
                            border.width: row.activeFocus ? 2 : 0; border.color: win.accent
                        }
                        contentItem: RowLayout {
                            Text { text: row.modelData.name; color: win.ink; font.pixelSize: 14
                                   elide: Text.ElideRight; Layout.fillWidth: true
                                   opacity: row.modelData.state === "none" ? 0.5 : 1 }
                            Text { visible: row.modelData.count > 0; text: row.modelData.count
                                   color: win.soft; font.pixelSize: 13 }
                        }
                    }
                }
                Text {
                    Layout.fillWidth: true; wrapMode: Text.Wrap; font.pixelSize: 13
                    color: backend.pads.length ? "#8fd694" : win.soft
                    text: backend.pads.length ? "Manette : " + backend.pads[0] : "Aucune manette détectée"
                }
                Btn { text: "Comment ça marche"; Layout.fillWidth: true; onClicked: win.page = 1 }
            }
        }

        StackLayout {
            Layout.fillWidth: true; Layout.fillHeight: true
            currentIndex: win.page

            // Jeux
            ColumnLayout {
                spacing: 14
                RowLayout {
                    Layout.margins: 20; Layout.bottomMargin: 0; spacing: 12
                    Text { text: win.current ? win.current.name : "Tous les jeux"
                           color: win.ink; font.pixelSize: 24; font.bold: true
                           Layout.fillWidth: true; elide: Text.ElideRight }
                    TextField {
                        placeholderText: "Rechercher"
                        placeholderTextColor: win.soft
                        color: win.ink; font.pixelSize: 15; padding: 10
                        Layout.preferredWidth: 200
                        background: Rectangle { color: win.panel; radius: 8
                            border.color: parent.activeFocus ? win.accent : "#3a3d54" }
                        onTextChanged: backend.search(text)
                    }
                    Btn { text: "Importer un dossier"; primary: true; enabled: !backend.busy
                          onClicked: folderDialog.open() }
                }

                // État du moteur de la console choisie
                Rectangle {
                    visible: win.current !== null && (win.current.state !== "ready" || win.current.note !== "")
                    Layout.fillWidth: true; Layout.leftMargin: 20; Layout.rightMargin: 20
                    implicitHeight: stateRow.implicitHeight + 24
                    radius: 10; color: win.panel
                    RowLayout {
                        id: stateRow
                        anchors.fill: parent; anchors.margins: 12; spacing: 12
                        Text {
                            Layout.fillWidth: true; wrapMode: Text.Wrap
                            color: win.ink; font.pixelSize: 15
                            text: {
                                if (!win.current) return ""
                                const n = win.current.note ? "\n" + win.current.note : ""
                                switch (win.current.state) {
                                case "install": return "Il manque le moteur qui imite cette console. BernEMU peut l'installer depuis " + win.current.source + "." + n
                                case "bios": return "Cette console a besoin de son logiciel d'origine (BIOS). " + win.current.note
                                case "none": return "Aucun moteur pour cette console dans les dépôts de ce PC. Elle viendra dans une prochaine version." + n
                                }
                                return win.current.note
                            }
                        }
                        Btn { visible: win.current !== null && win.current.state === "install"
                              text: "Installer"; primary: true; enabled: !backend.busy
                              onClicked: backend.install(win.current.id) }
                        Btn { visible: win.current !== null && win.current.state === "bios" && win.current.url !== ""
                              text: "Site officiel"; onClicked: Qt.openUrlExternally(win.current.url)
                              }
                        Btn { visible: win.current !== null && win.current.state === "bios"
                              text: "Ouvrir le dossier"; onClicked: backend.openBiosFolder() }
                        Btn { visible: win.current !== null && win.current.state === "bios"
                              text: "Revérifier"; onClicked: backend.refresh() }
                    }
                }

                ListView {
                    id: gameList
                    Layout.fillWidth: true; Layout.fillHeight: true
                    Layout.leftMargin: 20; Layout.rightMargin: 20
                    clip: true; spacing: 6
                    model: backend.games
                    ScrollBar.vertical: ScrollBar {}
                    delegate: Rectangle {
                        id: card
                        required property var modelData
                        width: gameList.width - 14; height: 60; radius: 10
                        color: win.panel
                        opacity: modelData.missing ? 0.5 : 1
                        RowLayout {
                            anchors.fill: parent; anchors.leftMargin: 16; anchors.rightMargin: 10
                            ColumnLayout {
                                spacing: 2
                                Text { text: card.modelData.title; color: win.ink; font.pixelSize: 16
                                       textFormat: Text.PlainText
                                       elide: Text.ElideRight; Layout.fillWidth: true }
                                Text { text: card.modelData.missing ? "Fichier introuvable" : card.modelData.systemName
                                       color: win.soft; font.pixelSize: 13 }
                            }
                            Btn { text: card.modelData.favorite ? "★" : "☆"
                                  Accessible.name: "Favori"
                                  onClicked: backend.toggleFavorite(card.modelData.id) }
                            Btn { text: "Retirer"; visible: card.modelData.missing
                                  onClicked: backend.removeGame(card.modelData.id) }
                            Btn { text: "Disque " + (card.modelData.disc + 1) + "/" + card.modelData.discs
                                  visible: card.modelData.discs > 1
                                  enabled: !backend.busy && !card.modelData.missing
                                  onClicked: discDialog.show(card.modelData) }
                            Btn { text: "Jouer"; primary: true
                                  enabled: !backend.busy && !card.modelData.missing
                                  onClicked: backend.play(card.modelData.id) }
                        }
                    }
                    Text {
                        anchors.centerIn: parent; visible: gameList.count === 0
                        width: parent.width - 80; wrapMode: Text.Wrap
                        horizontalAlignment: Text.AlignHCenter
                        color: win.soft; font.pixelSize: 16
                        text: "Aucun jeu ici pour l'instant.\nClique sur « Importer un dossier » et choisis l'endroit où sont tes ROMs."
                    }
                }
                Text { visible: backend.busy !== ""; text: backend.busy; color: win.accent
                       font.pixelSize: 15; Layout.leftMargin: 20; Layout.bottomMargin: 14 }
            }

            // Aide
            ScrollView {
                id: help
                contentWidth: availableWidth
                Text {
                    width: help.availableWidth; padding: 28
                    color: win.ink; font.pixelSize: 16; lineHeight: 1.3
                    wrapMode: Text.Wrap; textFormat: Text.MarkdownText
                    text: "# Comment ça marche\n\n"
                        + "**Un émulateur** est un programme qui imite une ancienne console. **Une ROM** est la copie d'un jeu.\n\n"
                        + "BernEMU n'imite rien lui-même. Il installe les bons émulateurs, range tes jeux et lance le tout. "
                        + "Pour la plupart des consoles, il utilise **RetroArch**, qui charge un petit module appelé « cœur » pour chaque machine.\n\n"
                        + "## Pour jouer\n\n"
                        + "1. Clique sur **Importer un dossier** et choisis l'endroit où sont tes ROMs. Tes fichiers ne sont ni déplacés ni modifiés.\n"
                        + "2. Choisis une console à gauche. Si son moteur manque, clique sur **Installer**.\n"
                        + "3. Clique sur **Jouer**.\n\n"
                        + "## En jeu, avec RetroArch\n\n"
                        + "- **Échap**, deux fois : quitter et revenir à BernEMU.\n"
                        + "- **F1**, ou **Start + Select** à la manette : ouvrir le menu.\n"
                        + "- **F2** : sauvegarder la partie. **F4** : la recharger.\n\n"
                        + "## En jeu, sur PlayStation 1\n\n"
                        + "- **Échap** : quitter et revenir à BernEMU.\n"
                        + "- **F1** : sauvegarder la partie. **F3** : la recharger.\n"
                        + "- Si le jeu demande un autre disque : **Échap**, puis le bouton **Disque 1/2** à côté du jeu, puis **Continuer** sur le bon disque.\n"
                        + "- Le premier lancement d'un disque .chd prend quelques secondes, le temps de le convertir.\n\n"
                        + "## En jeu, sur Dreamcast\n\n"
                        + "- **Échap** : quitter et revenir à BernEMU.\n"
                        + "- **Select** (ou **Back**) à la manette, ou **Tab** : ouvrir le menu pour sauvegarder, changer de disque ou quitter.\n\n"
                        + "## En jeu, sur PlayStation 3\n\n"
                        + "- **Échap** : quitter et revenir à BernEMU. **Ctrl+S** : sauvegarder l'état du jeu.\n"
                        + "- Si l'émulateur RPCS3 montre un message d'accueil, coche la case pour l'accepter, et décoche « Show at startup » pour ne plus le voir.\n"
                        + "- Le premier démarrage d'un jeu peut prendre plusieurs minutes, le temps de le préparer pour ton PC.\n"
                        + "- Un jeu peut être un fichier .iso ou un dossier qui contient PS3_GAME. Un .iso chiffré a besoin de sa clé .dkey à côté de lui.\n\n"
                        + "## En jeu, sur Xbox 360\n\n"
                        + "- **Alt+F4** : quitter et revenir à BernEMU. **Échap** ou **F11** : quitter le plein écran.\n"
                        + "- La première fois, choisis **Create Profile** : sans profil, tes parties ne sont pas sauvegardées.\n"
                        + "- L'émulateur Xenia est expérimental. Un jeu peut mal s'afficher, ralentir ou refuser de démarrer.\n"
                        + "- Un jeu peut être un fichier .iso, un dossier qui contient default.xex, ou un jeu numérique (un fichier sans extension).\n\n"
                        + "## Un jeu n'est pas reconnu ?\n\n"
                        + "Certains fichiers, comme .iso, .chd ou .zip, servent à plusieurs consoles. "
                        + "Range-les dans un dossier au nom de la console : psx, psp, dreamcast, neogeo, mame…\n\n"
                        + "## Le BIOS\n\n"
                        + "Le BIOS est le programme de démarrage de la console. Sur PlayStation 1, certains jeux marchent mieux avec le vrai. "
                        + "BernEMU ne le fournit pas, car il est protégé par le droit d'auteur. Copie le tien dans :\n\n"
                        + backend.biosDir + "\n\nBernEMU " + backend.version
                }
            }
        }
    }
}
