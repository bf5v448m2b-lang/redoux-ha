// Joue les cas de tests/donnees/grille_cas.json avec la logique de la carte (frontend/grille.js).
// Usage : node tests/grille_cas.js   (code de sortie 0 si tout est conforme)
const fs = require("fs");
const path = require("path");
const G = require(path.join(__dirname, "..", "custom_components", "chauffage_predictif", "frontend", "grille.js"));
const cas = JSON.parse(fs.readFileSync(path.join(__dirname, "donnees", "grille_cas.json"), "utf8")).cas;

function cases(plages) {
  const c = new Array(G.NB_CASES).fill("0");
  for (const [a, b] of plages) for (let i = a; i < b; i++) c[i] = "1";
  return c.join("");
}

let echecs = 0;
for (const un of cas) {
  let g = G.grilleVide();
  for (const op of un.operations) {
    if (op[0] === "appliquer") g = G.appliquer(g, op[1], cases(op[2]));
    else if (op[0] === "resuivre") g = G.resuivre(g, op[1]);
  }
  const erreurs = [];
  for (const jour of G.JOURS) {
    const voulu = cases(un.attendu.jours[jour] || []);
    if (g.jours[jour] !== voulu) erreurs.push("jour " + jour);
  }
  for (const jour of Object.keys(G.REFERENCE)) {
    const voulu = jour in un.attendu.suit ? un.attendu.suit[jour] : true;
    if (g.suit[jour] !== voulu) erreurs.push("suit " + jour);
  }
  console.log((erreurs.length ? "ECHEC " : "OK    ") + un.nom + (erreurs.length ? " : " + erreurs.join(", ") : ""));
  if (erreurs.length) echecs++;
}
process.exit(echecs ? 1 : 0);
