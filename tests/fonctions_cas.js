// Cas de la carte « Fonctions » (frontend/fonctions.js) : fonctions pures seulement.
// Usage : node tests/fonctions_cas.js   (code de sortie 0 si tout est conforme)
const path = require("path");
const F = require(path.join(__dirname, "..", "custom_components", "chauffage_predictif", "frontend", "fonctions.js"));

let echecs = 0;
function verifier(condition, nom) {
  console.log((condition ? "OK    " : "ECHEC ") + nom);
  if (!condition) echecs++;
}
const egal = (a, b) => JSON.stringify(a) === JSON.stringify(b);

verifier(egal(F.segmentsGras("un **gras** puis rien"), [{texte: "un ", gras: false}, {texte: "gras", gras: true}, {texte: " puis rien", gras: false}]),
  "segments : le gras est repéré");
verifier(egal(F.segmentsGras("sans gras"), [{texte: "sans gras", gras: false}]), "segments : texte simple");
verifier(egal(F.lignesMarkdown("- **A** : b\n\nTexte\n- c"), [
  {puce: true, segments: [{texte: "A", gras: true}, {texte: " : b", gras: false}]},
  {puce: false, segments: [{texte: "Texte", gras: false}]},
  {puce: true, segments: [{texte: "c", gras: false}]}]), "lignes : puces, texte, lignes vides ignorées");
verifier(egal(F.lignesMarkdown(null), []), "lignes : texte absent");

const gaz = {cle: "gaz", titre: "Suivi du gaz", onglet_titre: "Gaz", active: false};
verifier(F.messageChangement(gaz, true, false) === "Suivi du gaz activé : l'onglet Gaz est ajouté.", "message : activation avec onglet");
verifier(F.messageChangement({cle: "gaz", titre: "Suivi du gaz", onglet_titre: "Gaz", active: true}, true, true) === "Suivi du gaz activé.",
  "message : choix enregistrés d'une fonction déjà active");
verifier(F.messageChangement({cle: "gaz", titre: "Suivi du gaz", onglet_titre: "Gaz", active: true}, false, true) === "Suivi du gaz désactivé : l'onglet Gaz est retiré.",
  "message : désactivation avec onglet");
verifier(F.messageChangement({cle: "notifications", titre: "Notifications", onglet_titre: null, active: false}, true, false) === "Notifications activé.",
  "message : fonction sans onglet");

verifier(egal(F.reglagesDeSaisie("gaz", {gazpar: "sensor.x", prix: "0,106"}), {gazpar: "sensor.x", prix_kwh: 0.106}), "réglages du gaz : virgule décimale");
verifier(egal(F.reglagesDeSaisie("gaz", {gazpar: "", prix: ""}), {}), "réglages du gaz : rien saisi");
verifier(egal(F.reglagesDeSaisie("exterieur", {sonde: "sensor.t"}), {sonde: "sensor.t"}), "réglages du thermomètre extérieur");
verifier(egal(F.reglagesDeSaisie("notifications", {services: ["notify.a"]}), {services: ["notify.a"]}), "réglages des notifications");
verifier(egal(F.reglagesDeSaisie("piles", {gazpar: "x"}), {}), "fonction sans réglage : rien envoyé");

verifier(egal(F.saisieInitiale({cle: "gaz", reglages: {gazpar: null, prix_kwh: null}, choix: [{valeur: "sensor.u", nom: "Gazpar"}]}), {gazpar: "sensor.u", prix: ""}),
  "saisie du gaz : l'unique capteur est proposé");
verifier(egal(F.saisieInitiale({cle: "gaz", reglages: {gazpar: "sensor.a", prix_kwh: 0.1}, choix: [{valeur: "sensor.a"}, {valeur: "sensor.b"}]}), {gazpar: "sensor.a", prix: "0.1"}),
  "saisie du gaz : les réglages actuels");
verifier(F.ATTENTE_MAX_MS === 20000, "attente du rechargement : 20 s au plus");

verifier(F.TEXTE_RECHARGEMENT === "Rechargement de l'intégration…", "bouton occupé : texte du rechargement");
verifier(F.TEXTE_AIDE === "Activer ou désactiver une fonction recharge l'intégration en quelques secondes. Home Assistant ne redémarre pas.", "aide permanente de la carte");

process.exit(echecs ? 1 : 0);
