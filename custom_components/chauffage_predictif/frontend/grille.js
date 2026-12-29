/* Carte « Programme » du chauffage : grille horaire de la semaine (cases de 30 minutes) par zone.
 *
 * JavaScript pur : ni build, ni dépendance, ni CDN. La logique de la grille (en tête du fichier) est la même que
 * celle de `grille.py` ; elle est exportée par `module.exports` pour les tests croisés (`tests/grille_cas.js`).
 * Carte : `type: custom:chauffage-predictif-grille`. */

/* ------------------------------------------------------------------ langue */
// Phrases traduites, reçues du tableau de bord (`textes` de la carte : {français: traduction}) ; vide en français.
const TEXTES = {};
function T(texte, ...valeurs) {
  return (TEXTES[texte] || texte).replace(/\{(\d)\}/g, (_tout, i) => String(valeurs[Number(i)]));
}

/* ------------------------------------------------------------------ logique pure (miroir de grille.py) */
const JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"];
const NOMS_COURTS = {lundi: "Lun", mardi: "Mar", mercredi: "Mer", jeudi: "Jeu", vendredi: "Ven", samedi: "Sam", dimanche: "Dim"};
const NB_CASES = 48;                 // cases par jour (une case = 30 minutes)
const CASES_PAR_LIGNE = 24;          // un jour = deux lignes de 24 cases (00 h-12 h et 12 h-24 h)
// Jour qui suit -> sa référence (le lundi pour mardi à vendredi, le samedi pour le dimanche).
const REFERENCE = {mardi: "lundi", mercredi: "lundi", jeudi: "lundi", vendredi: "lundi", dimanche: "samedi"};

function grilleVide() {
  const jours = {};
  for (const j of JOURS) jours[j] = "0".repeat(NB_CASES);
  const suit = {};
  for (const j of Object.keys(REFERENCE)) suit[j] = true;
  return {jours: jours, suit: suit, modele_de: null};
}

function copie(grille) {
  return JSON.parse(JSON.stringify(grille));
}

// Nouvelle grille où `jour` vaut `cases` (48 caractères '0'/'1') ; la grille d'origine n'est pas modifiée.
function appliquer(grille, jour, cases) {
  if (JOURS.indexOf(jour) < 0) throw new Error("jour inconnu : " + jour);
  if (typeof cases !== "string" || cases.length !== NB_CASES || /[^01]/.test(cases)) throw new Error("48 cases attendues");
  const res = copie(grille);
  res.jours[jour] = cases;
  if (jour in REFERENCE) {
    if (cases !== res.jours[REFERENCE[jour]]) res.suit[jour] = false;
  } else {
    for (const suivant of Object.keys(REFERENCE)) {
      if (REFERENCE[suivant] === jour && res.suit[suivant]) res.jours[suivant] = cases;
    }
  }
  return res;
}

// Le jour suit de nouveau sa référence et en reçoit les cases.
function resuivre(grille, jour) {
  const res = copie(grille);
  if (jour in REFERENCE) {
    res.suit[jour] = true;
    res.jours[jour] = res.jours[REFERENCE[jour]];
  }
  return res;
}

function changerCase(cases, i, valeur) {
  return cases.substring(0, i) + (valeur ? "1" : "0") + cases.substring(i + 1);
}

/* ------------------------------------------------------------------ carte (navigateur seulement) */
const CSS = `
  :host { display: block; }
  ha-card { padding: 12px 16px 16px; }
  .onglets { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 10px; }
  .onglet { border: 1px solid var(--divider-color, #ccc); background: transparent; color: var(--primary-text-color);
    border-radius: 16px; padding: 6px 14px; font: inherit; cursor: pointer; }
  .onglet.actif { background: var(--primary-color, #03a9f4); color: var(--text-primary-color, #fff); border-color: transparent; }
  .bandeau { background: var(--secondary-background-color, #eee); color: var(--primary-text-color); border-radius: 8px;
    padding: 8px 12px; margin-bottom: 10px; font-size: 14px; }
  .jour { margin-bottom: 10px; }
  .entete { display: flex; align-items: center; gap: 8px; min-height: 24px; }
  .nom { font-weight: 600; width: 34px; }
  .etiquette { font-size: 12px; color: var(--secondary-text-color); }
  .lien { border: 0; background: transparent; color: var(--primary-color, #03a9f4); font: inherit; font-size: 12px;
    padding: 2px 4px; cursor: pointer; text-decoration: underline; }
  .grille { touch-action: pan-y; user-select: none; -webkit-user-select: none; }
  .heures, .ligne { display: grid; grid-template-columns: repeat(24, minmax(12px, 1fr)); column-gap: 1px; }
  .heures span { grid-column: span 4; font-size: 9px; line-height: 11px; color: var(--secondary-text-color); }
  .ligne { margin-bottom: 2px; }
  .case { height: 22px; box-sizing: border-box; border-radius: 3px; background: var(--secondary-background-color, #e8e8e8);
    border: 1px solid var(--divider-color, #d0d0d0); }
  .case.on { background: var(--state-climate-heat-color, #ff8100); border-color: var(--state-climate-heat-color, #ff8100); }
  .actions { display: flex; gap: 10px; margin-top: 14px; }
  .bouton { flex: 1; min-height: 44px; border-radius: 22px; border: 1px solid var(--primary-color, #03a9f4); font: inherit;
    font-weight: 600; cursor: pointer; background: transparent; color: var(--primary-color, #03a9f4); }
  .bouton.plein { background: var(--primary-color, #03a9f4); color: var(--text-primary-color, #fff); }
  .bouton[disabled] { opacity: .5; cursor: default; }
  .message { margin-top: 10px; font-size: 14px; color: var(--primary-text-color); }
  .message.erreur { color: var(--error-color, #db4437); }
  .aide { margin-top: 12px; font-size: 12px; color: var(--secondary-text-color); }
  p { margin: 0 0 12px; }
`;

function creer(balise, classe, texte) {
  const e = document.createElement(balise);
  if (classe) e.className = classe;
  if (texte !== undefined) e.textContent = texte;
  return e;
}

// Phrase d'erreur lisible : les erreurs de HA arrivent en objet {message} ou en texte.
function phraseErreur(erreur) {
  const texte = erreur && (erreur.message || erreur.error || String(erreur));
  if (erreur && erreur.translation_key === "programme_administrateur") return texte;
  return T("Ça n'a pas marché : {0}", texte || T("erreur inconnue")) + ". " + T("Réessayez dans un instant.");
}

if (typeof HTMLElement !== "undefined" && typeof customElements !== "undefined") {
  class ChauffageGrilleCarte extends HTMLElement {
    constructor() {
      super();
      this._hass = null;
      this._lecture = null;       // réponse de `programme_lire`
      this._travail = {};         // zone -> grille en cours de modification
      this._reference = {};       // zone -> grille telle qu'elle a été lue ou enregistrée (texte JSON)
      this._zone = null;
      this._message = null;
      this._erreur = false;
      this._occupe = false;
      this._glisse = null;        // {valeur} pendant un glissement
      this._demande = false;
      this.attachShadow({mode: "open"});
    }

    setConfig(config) {
      this._config = config || {};
      Object.assign(TEXTES, this._config.textes || {});
    }

    getCardSize() {
      return 12;
    }

    set hass(hass) {
      this._hass = hass;
      if (!this._demande) {
        this._demande = true;
        this._charger();
      }
    }

    async _appeler(service, donnees) {
      const r = await this._hass.callWS({type: "call_service", domain: "chauffage_predictif", service: service,
        service_data: donnees || {}, return_response: true});
      return (r && r.response) || r || {};
    }

    async _charger(message) {
      try {
        this._lecture = await this._appeler("programme_lire");
        this._travail = {};
        this._reference = {};
        for (const code of Object.keys(this._lecture.grilles || {})) {
          this._travail[code] = copie(this._lecture.grilles[code]);
          this._reference[code] = JSON.stringify(this._lecture.grilles[code]);
        }
        const codes = (this._lecture.zones || []).map((z) => z.code);
        if (!this._zone || codes.indexOf(this._zone) < 0) this._zone = codes[0] || null;
        this._message = message || null;
        this._erreur = false;
      } catch (e) {
        this._message = phraseErreur(e);
        this._erreur = true;
      }
      this._afficher();
    }

    _modifiee(code) {
      return this._travail[code] && JSON.stringify(this._travail[code]) !== this._reference[code];
    }

    _afficher() {
      const racine = this.shadowRoot;
      while (racine.firstChild) racine.removeChild(racine.firstChild);
      const style = creer("style");
      style.textContent = CSS;
      racine.appendChild(style);
      const carte = creer("ha-card");
      racine.appendChild(carte);
      if (!this._lecture) {
        carte.appendChild(creer("p", "", this._message || T("Chargement du programme…")));
        return;
      }
      const zones = this._lecture.zones || [];
      if (!zones.length) {
        carte.appendChild(creer("p", "", T("Aucune zone n'est réglée. Ajoutez une zone depuis la page de l'intégration.")));
        return;
      }
      const onglets = creer("div", "onglets");
      for (const z of zones) {
        const b = creer("button", "onglet" + (z.code === this._zone ? " actif" : ""), (z.nom || z.code) + (this._modifiee(z.code) ? " •" : ""));
        b.addEventListener("click", () => {
          this._zone = z.code;
          this._message = null;
          this._afficher();
        });
        onglets.appendChild(b);
      }
      carte.appendChild(onglets);
      const grille = this._travail[this._zone];
      const pas_enregistree = (this._lecture.non_enregistrees || []).indexOf(this._zone) >= 0;
      const proposee = (this._lecture.proposees || []).indexOf(this._zone) >= 0;
      if (grille && grille.modele_de && pas_enregistree) {
        carte.appendChild(creer("div", "bandeau", T("Copie du programme de {0} : modifiez-le si besoin.", this._nomZone(grille.modele_de))));
      } else if (grille && proposee && pas_enregistree) {
        carte.appendChild(creer("div", "bandeau", T("Semaine proposée : modifiez-la si besoin, puis appuyez sur Enregistrer.")));
      }
      if (grille) carte.appendChild(this._construireGrille(grille));
      const actions = creer("div", "actions");
      const annuler = creer("button", "bouton", T("Annuler"));
      annuler.disabled = this._occupe;
      annuler.addEventListener("click", () => this._charger());
      const enregistrer = creer("button", "bouton plein", T("Enregistrer"));
      enregistrer.disabled = this._occupe || !grille;
      enregistrer.addEventListener("click", () => this._enregistrer());
      actions.appendChild(annuler);
      actions.appendChild(enregistrer);
      carte.appendChild(actions);
      this._ajouterMessage(carte);
      carte.appendChild(creer("div", "aide", T("Case orange = Confort. Le reste du temps = Éco. Une absence posée dans votre calendrier passe avant ce programme.")));
    }

    _nomZone(code) {
      const z = (this._lecture.zones || []).find((x) => x.code === code);
      return (z && z.nom) || code;
    }

    _ajouterMessage(carte) {
      if (this._message) carte.appendChild(creer("div", "message" + (this._erreur ? " erreur" : ""), this._message));
    }

    _construireGrille(grille) {
      const conteneur = creer("div", "grille");
      for (const jour of JOURS) {
        const bloc = creer("div", "jour");
        const entete = creer("div", "entete");
        entete.appendChild(creer("span", "nom", T(NOMS_COURTS[jour])));
        const etiquette = creer("span", "etiquette");
        etiquette.dataset.etiquette = jour;
        entete.appendChild(etiquette);
        if (jour in REFERENCE) {
          const lien = creer("button", "lien", T("suivre " + REFERENCE[jour]));
          lien.dataset.lien = jour;
          lien.addEventListener("click", () => {
            this._travail[this._zone] = resuivre(this._travail[this._zone], jour);
            this._majCases();
          });
          entete.appendChild(lien);
        }
        bloc.appendChild(entete);
        for (let moitie = 0; moitie < 2; moitie++) {
          const heures = creer("div", "heures");
          for (let h = 0; h < 12; h += 2) heures.appendChild(creer("span", "", (moitie * 12 + h) + (Object.keys(TEXTES).length ? ":00" : " h")));
          bloc.appendChild(heures);
          const ligne = creer("div", "ligne");
          for (let k = 0; k < CASES_PAR_LIGNE; k++) {
            const c = creer("div", "case");
            c.dataset.jour = jour;
            c.dataset.i = String(moitie * CASES_PAR_LIGNE + k);
            ligne.appendChild(c);
          }
          bloc.appendChild(ligne);
        }
        conteneur.appendChild(bloc);
      }
      conteneur.addEventListener("pointerdown", (e) => this._debutGlisse(e));
      conteneur.addEventListener("pointermove", (e) => this._suiteGlisse(e));
      for (const nom of ["pointerup", "pointercancel"]) conteneur.addEventListener(nom, () => { this._glisse = null; });
      this._grilleDom = conteneur;
      this._majCases();
      return conteneur;
    }

    // Reflète la grille de travail dans les cases, les étiquettes et les boutons (recopie visible tout de suite).
    _majCases() {
      const grille = this._travail[this._zone];
      if (!grille || !this._grilleDom) return;
      for (const c of this._grilleDom.querySelectorAll(".case")) {
        c.classList.toggle("on", grille.jours[c.dataset.jour].charAt(Number(c.dataset.i)) === "1");
      }
      for (const jour of Object.keys(REFERENCE)) {
        const etiquette = this._grilleDom.querySelector('[data-etiquette="' + jour + '"]');
        const lien = this._grilleDom.querySelector('[data-lien="' + jour + '"]');
        const suit = grille.suit[jour];
        etiquette.textContent = suit ? T("comme " + REFERENCE[jour]) : T("modifié");
        lien.style.display = suit ? "none" : "";
      }
    }

    _caseSous(e) {
      const e2 = this.shadowRoot.elementFromPoint(e.clientX, e.clientY);
      return e2 && e2.classList && e2.classList.contains("case") ? e2 : null;
    }

    _poser(c, valeur) {
      const grille = this._travail[this._zone];
      const jour = c.dataset.jour;
      const i = Number(c.dataset.i);
      if ((grille.jours[jour].charAt(i) === "1") === valeur) return;
      this._travail[this._zone] = appliquer(grille, jour, changerCase(grille.jours[jour], i, valeur));
      this._majCases();
    }

    _debutGlisse(e) {
      const c = this._caseSous(e);
      if (!c) return;
      const grille = this._travail[this._zone];
      // La première case touchée décide : elle était vide -> on coche ; elle était cochée -> on décoche.
      this._glisse = {valeur: grille.jours[c.dataset.jour].charAt(Number(c.dataset.i)) !== "1"};
      this._poser(c, this._glisse.valeur);
      e.preventDefault();
    }

    _suiteGlisse(e) {
      if (!this._glisse) return;
      const c = this._caseSous(e);
      if (c) this._poser(c, this._glisse.valeur);
    }

    async _enregistrer() {
      this._occupe = true;
      this._message = T("Enregistrement…");
      this._erreur = false;
      this._afficher();
      try {
        const r = await this._appeler("programme_enregistrer", {zone: this._zone, grille: this._travail[this._zone]});
        this._occupe = false;
        this._travail[this._zone] = copie(r.grille || this._travail[this._zone]);
        this._reference[this._zone] = JSON.stringify(this._travail[this._zone]);
        this._lecture.non_enregistrees = (this._lecture.non_enregistrees || []).filter((c) => c !== this._zone);
        this._message = T("Programme enregistré : {0} événements", r.evenements);
        this._erreur = false;
      } catch (e) {
        this._occupe = false;
        this._message = phraseErreur(e);
        this._erreur = true;
      }
      this._afficher();
    }
  }

  if (!customElements.get("chauffage-predictif-grille")) {
    customElements.define("chauffage-predictif-grille", ChauffageGrilleCarte);
  }
  window.customCards = window.customCards || [];
  window.customCards.push({type: "chauffage-predictif-grille", name: "Warm Spell (Redoux) : programme / schedule",
    description: "Semaine par zone. Weekly schedule by zone."});
}

if (typeof module !== "undefined" && module.exports) {
  module.exports = {JOURS, NB_CASES, REFERENCE, grilleVide, appliquer, resuivre, changerCase};
}
