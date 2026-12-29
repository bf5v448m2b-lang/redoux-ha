/* Carte « Fonctions » du chauffage : activer ou désactiver les fonctions facultatives sans quitter le panneau.
 *
 * JavaScript pur : ni build, ni dépendance, ni CDN. La carte appelle deux services de l'intégration avec réponse :
 * `fonctions_lire` (ce qui existe, ce qui a été trouvé) et `fonction_regler` (activer ou désactiver). Un changement recharge
 * l'intégration : la carte attend la fin du rechargement (20 s au plus), garde un message dans `sessionStorage`, puis
 * recharge la page. L'adresse ne change pas : on reste sur l'onglet Fonctions et le message s'affiche en haut de la carte.
 * Les fonctions pures (en tête du fichier) sont exportées par `module.exports` pour les tests (`tests/fonctions_cas.js`).
 * Carte : `type: custom:chauffage-fonctions`. */

/* ------------------------------------------------------------------ langue */
// Phrases traduites, reçues du tableau de bord (`textes` de la carte : {français: traduction}) ; vide en français.
const TEXTES = {};
function T(texte, ...valeurs) {
  return (TEXTES[texte] || texte).replace(/\{(\d)\}/g, (_tout, i) => String(valeurs[Number(i)]));
}

/* ------------------------------------------------------------------ logique pure */
const CLE_MESSAGE = "chauffage_fonctions_message";
const ATTENTE_MAX_MS = 20000;
const PAS_ATTENTE_MS = 1000;

// Découpe une ligne de markdown en segments {texte, gras} (le gras est écrit **comme ceci**).
function segmentsGras(ligne) {
  const res = [];
  const morceaux = String(ligne).split("**");
  for (let i = 0; i < morceaux.length; i++) {
    if (morceaux[i] !== "") res.push({texte: morceaux[i], gras: i % 2 === 1});
  }
  return res;
}

// Texte markdown court (lignes « - ... ») -> [{puce: bool, segments}]
function lignesMarkdown(texte) {
  const res = [];
  for (const brute of String(texte || "").split("\n")) {
    const ligne = brute.trim();
    if (!ligne) continue;
    const puce = ligne.startsWith("- ");
    res.push({puce: puce, segments: segmentsGras(puce ? ligne.substring(2) : ligne)});
  }
  return res;
}

// Message affiché après le rechargement : « Suivi du gaz activé : la page Gaz est ajoutée. »
function messageChangement(fonction, active, avaitOnglet) {
  const titre = fonction.titre;
  if (active) {
    if (fonction.onglet_titre && !fonction.active) return T("{0} activé : la page {1} est ajoutée.", titre, fonction.onglet_titre);
    return T("{0} activé.", titre);
  }
  if (fonction.onglet_titre && avaitOnglet) return T("{0} désactivé : la page {1} est retirée.", titre, fonction.onglet_titre);
  return T("{0} désactivé.", titre);
}

// Réglages à envoyer pour une fonction, depuis la saisie de la carte (seulement ce qui est utile à cette fonction).
function reglagesDeSaisie(cle, saisie) {
  const s = saisie || {};
  if (cle === "gaz") {
    const r = {};
    if (s.gazpar) r.gazpar = s.gazpar;
    if (s.prix !== undefined && s.prix !== null && String(s.prix).trim() !== "") r.prix_kwh = Number(String(s.prix).replace(",", "."));
    return r;
  }
  if (cle === "exterieur") return s.sonde ? {sonde: s.sonde} : {};
  if (cle === "notifications") return {services: (s.services || []).slice()};
  return {};
}

// Saisie de départ d'une fonction : les réglages actuels, sinon l'unique candidat.
function saisieInitiale(fonction) {
  const r = fonction.reglages || {};
  const choix = (fonction.choix || []).map((c) => c.valeur);
  if (fonction.cle === "gaz") {
    return {gazpar: r.gazpar || (choix.length === 1 ? choix[0] : ""), prix: r.prix_kwh === null || r.prix_kwh === undefined ? "" : String(r.prix_kwh)};
  }
  if (fonction.cle === "exterieur") return {sonde: r.sonde || ""};
  if (fonction.cle === "notifications") return {services: (r.services || []).slice()};
  return {};
}

/* ------------------------------------------------------------------ carte (navigateur seulement) */
const TEXTE_AIDE = "Activer ou désactiver une fonction recharge l'intégration en quelques secondes. Home Assistant ne redémarre pas.";
const TEXTE_RECHARGEMENT = "Rechargement de l'intégration…";

const CSS = `
  h2.titre_carte { margin: 0 0 4px; font-size: 20px; font-weight: 600; color: var(--primary-text-color); }
  p.aide { margin: 0 0 12px; font-size: 14px; color: var(--secondary-text-color); }
  :host { display: block; }
  ha-card { padding: 12px 16px 16px; }
  .fonction { border-top: 1px solid var(--divider-color, #ccc); padding: 14px 0; }
  .fonction:first-of-type { border-top: 0; }
  .entete { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
  .titre { font-size: 17px; font-weight: 600; color: var(--primary-text-color); }
  .etat { font-size: 12px; border-radius: 12px; padding: 3px 10px; border: 1px solid var(--divider-color, #ccc);
    color: var(--secondary-text-color); white-space: nowrap; }
  .etat.active { background: var(--success-color, #43a047); color: #fff; border-color: transparent; }
  .phrase { margin: 6px 0 8px; color: var(--secondary-text-color); font-size: 14px; }
  details { margin: 6px 0; font-size: 14px; color: var(--primary-text-color); }
  summary { cursor: pointer; min-height: 32px; display: flex; align-items: center; color: var(--primary-color, #03a9f4); }
  details ul { margin: 6px 0; padding-left: 20px; }
  .detection { margin: 8px 0; padding: 0; list-style: none; font-size: 14px; }
  .detection li { margin: 4px 0; color: var(--primary-text-color); }
  .detection li.manque { color: var(--error-color, #db4437); }
  .champ { display: block; margin: 10px 0; font-size: 14px; color: var(--primary-text-color); }
  .champ span { display: block; margin-bottom: 4px; }
  select, input[type="number"] { width: 100%; box-sizing: border-box; min-height: 44px; font: inherit; padding: 6px 10px;
    border-radius: 8px; border: 1px solid var(--divider-color, #ccc); background: var(--card-background-color, #fff);
    color: var(--primary-text-color); }
  .case { display: flex; align-items: center; gap: 10px; min-height: 44px; font-size: 14px; color: var(--primary-text-color); }
  .case input { width: 22px; height: 22px; }
  .note { font-size: 12px; color: var(--secondary-text-color); margin: 4px 0; }
  .actions { display: flex; gap: 10px; margin-top: 10px; flex-wrap: wrap; }
  .bouton { flex: 1; min-width: 140px; min-height: 44px; border-radius: 22px; border: 1px solid var(--primary-color, #03a9f4);
    font: inherit; font-weight: 600; cursor: pointer; background: transparent; color: var(--primary-color, #03a9f4); }
  .bouton.plein { background: var(--primary-color, #03a9f4); color: var(--text-primary-color, #fff); }
  .bouton[disabled] { opacity: .5; cursor: default; }
  .message { margin: 0 0 12px; padding: 10px 12px; border-radius: 8px; font-size: 14px; color: var(--primary-text-color);
    background: var(--secondary-background-color, #eee); }
  .message.erreur { color: var(--error-color, #db4437); }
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
  return T("Ça n'a pas marché : {0}", texte || T("erreur inconnue"));
}

function lireMessageGarde() {
  try {
    const m = window.sessionStorage.getItem(CLE_MESSAGE);
    if (m) window.sessionStorage.removeItem(CLE_MESSAGE);
    return m || null;
  } catch (e) {
    return null;
  }
}

function garderMessage(texte) {
  try {
    window.sessionStorage.setItem(CLE_MESSAGE, texte);
  } catch (e) {
    /* la carte marche sans : le message n'apparaîtra simplement pas après le rechargement */
  }
}

function pause(ms) {
  return new Promise((ok) => setTimeout(ok, ms));
}

function ajouterTexte(parent, texte) {
  const liste = creer("ul");
  let courant = null;
  for (const l of lignesMarkdown(texte)) {
    const bloc = l.puce ? creer("li") : creer("p");
    for (const seg of l.segments) bloc.appendChild(seg.gras ? creer("strong", "", seg.texte) : document.createTextNode(seg.texte));
    if (l.puce) {
      liste.appendChild(bloc);
      courant = liste;
    } else {
      parent.appendChild(bloc);
    }
  }
  if (courant) parent.appendChild(liste);
}

if (typeof HTMLElement !== "undefined" && typeof customElements !== "undefined") {
  class ChauffageFonctionsCarte extends HTMLElement {
    constructor() {
      super();
      this._hass = null;
      this._lecture = null;
      this._saisie = {};          // clé de fonction -> saisie en cours
      this._message = lireMessageGarde();
      this._erreur = false;
      this._occupe = false;
      this._demande = false;
      this.attachShadow({mode: "open"});
    }

    setConfig(config) {
      this._config = config || {};
      Object.assign(TEXTES, this._config.textes || {});
    }

    getCardSize() {
      return 14;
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

    async _charger() {
      try {
        this._lecture = await this._appeler("fonctions_lire");
        for (const f of this._lecture.fonctions || []) {
          if (!this._saisie[f.cle]) this._saisie[f.cle] = saisieInitiale(f);
        }
      } catch (e) {
        this._message = phraseErreur(e) + ". " + T("Réessayez dans un instant.");
        this._erreur = true;
      }
      this._afficher();
    }

    _afficher() {
      const racine = this.shadowRoot;
      while (racine.firstChild) racine.removeChild(racine.firstChild);
      const style = creer("style");
      style.textContent = CSS;
      racine.appendChild(style);
      const carte = creer("ha-card");
      racine.appendChild(carte);
      carte.appendChild(creer("h2", "titre_carte", T("Fonctions facultatives")));
      carte.appendChild(creer("p", "aide", T(TEXTE_AIDE)));
      if (!this._administrateur()) {
        carte.appendChild(creer("p", "aide", T("Seul un administrateur de Home Assistant peut changer ces fonctions.")));
      }
      if (this._message) carte.appendChild(creer("div", "message" + (this._erreur ? " erreur" : ""), this._message));
      if (!this._lecture) {
        if (!this._message) carte.appendChild(creer("p", "", T("Chargement des fonctions…")));
        return;
      }
      for (const f of this._lecture.fonctions || []) carte.appendChild(this._construireFonction(f));
    }

    _construireFonction(f) {
      const bloc = creer("div", "fonction");
      const entete = creer("div", "entete");
      entete.appendChild(creer("span", "titre", f.titre));
      entete.appendChild(creer("span", "etat" + (f.active ? " active" : ""), f.active ? T("Activée") : T("Désactivée")));
      bloc.appendChild(entete);
      bloc.appendChild(creer("div", "phrase", f.phrase));
      const details = creer("details");
      details.appendChild(creer("summary", "", T("Ce qu'il faut")));
      ajouterTexte(details, f.prerequis);
      bloc.appendChild(details);
      const liste = creer("ul", "detection");
      for (const ligne of f.etat_prerequis || []) liste.appendChild(creer("li", ligne.startsWith("✗") ? "manque" : "", ligne));
      bloc.appendChild(liste);
      this._reglages(bloc, f);
      bloc.appendChild(this._actions(f));
      return bloc;
    }

    _reglages(bloc, f) {
      const saisie = this._saisie[f.cle] || (this._saisie[f.cle] = saisieInitiale(f));
      const choix = f.choix || [];
      if (f.cle === "gaz" || f.cle === "exterieur") {
        if (choix.length > 1 || (f.cle === "exterieur" && choix.length)) {
          const champ = creer("label", "champ");
          champ.appendChild(creer("span", "", f.cle === "gaz" ? T("Capteur de gaz") : T("Thermomètre extérieur")));
          const sel = creer("select");
          const cleChamp = f.cle === "gaz" ? "gazpar" : "sonde";
          sel.appendChild(creer("option", "", T("Choisissez…"))).value = "";
          for (const c of choix) {
            const o = creer("option", "", c.nom);
            o.value = c.valeur;
            sel.appendChild(o);
          }
          sel.value = saisie[cleChamp] || "";
          sel.addEventListener("change", () => { saisie[cleChamp] = sel.value; });
          champ.appendChild(sel);
          bloc.appendChild(champ);
        }
      }
      if (f.cle === "gaz" && choix.length) {
        const champ = creer("label", "champ");
        champ.appendChild(creer("span", "", T("Prix du kWh en euros (hors abonnement)")));
        const entree = creer("input");
        entree.type = "number";
        entree.step = "0.001";
        entree.min = "0.01";
        entree.max = "2";
        entree.inputMode = "decimal";
        entree.value = saisie.prix || "";
        entree.addEventListener("input", () => { saisie.prix = entree.value; });
        champ.appendChild(entree);
        bloc.appendChild(champ);
        bloc.appendChild(creer("div", "note", T("Les relevés de GRDF arrivent 2 à 3 jours après la consommation.")));
      }
      if (f.cle === "notifications" && choix.length) {
        const groupe = creer("div", "champ");
        groupe.appendChild(creer("span", "", T("Où envoyer les alertes")));
        for (const c of choix) {
          const ligne = creer("label", "case");
          const coche = creer("input");
          coche.type = "checkbox";
          coche.checked = (saisie.services || []).indexOf(c.valeur) >= 0;
          coche.addEventListener("change", () => {
            const liste = (saisie.services || []).filter((v) => v !== c.valeur);
            if (coche.checked) liste.push(c.valeur);
            saisie.services = liste;
          });
          ligne.appendChild(coche);
          ligne.appendChild(creer("span", "", c.nom));
          groupe.appendChild(ligne);
        }
        bloc.appendChild(groupe);
      }
    }

    _administrateur() {
      const personne = this._hass && this._hass.user;
      return !personne || personne.is_admin !== false;
    }

    _actions(f) {
      const actions = creer("div", "actions");
      if (!this._administrateur()) return actions;
      const reglable = ["gaz", "exterieur", "notifications"].indexOf(f.cle) >= 0;
      if (this._occupe && this._cleOccupee === f.cle) {
        const b = creer("button", "bouton plein", T(TEXTE_RECHARGEMENT));
        b.disabled = true;
        actions.appendChild(b);
        return actions;
      }
      if (!f.active) {
        const b = creer("button", "bouton plein", T("Activer"));
        b.disabled = this._occupe;
        b.addEventListener("click", () => this._changer(f, true));
        actions.appendChild(b);
      } else {
        if (reglable) {
          const e = creer("button", "bouton plein", T("Enregistrer les choix"));
          e.disabled = this._occupe;
          e.addEventListener("click", () => this._changer(f, true));
          actions.appendChild(e);
        }
        const b = creer("button", "bouton", T("Désactiver"));
        b.disabled = this._occupe;
        b.addEventListener("click", () => this._changer(f, false));
        actions.appendChild(b);
      }
      return actions;
    }

    async _changer(f, active) {
      this._occupe = true;
      this._cleOccupee = f.cle;
      this._message = T(active ? "Activation en cours…" : "Désactivation en cours…");
      this._erreur = false;
      this._afficher();
      try {
        const donnees = {cle: f.cle, active: active};
        if (active) donnees.reglages = reglagesDeSaisie(f.cle, this._saisie[f.cle]);
        await this._appeler("fonction_regler", donnees);
      } catch (e) {
        this._occupe = false;
        this._message = phraseErreur(e);
        this._erreur = true;
        this._afficher();
        return;
      }
      const fin = Date.now() + ATTENTE_MAX_MS;
      let fini = false;
      while (Date.now() < fin && !fini) {
        await pause(PAS_ATTENTE_MS);
        try {
          const r = await this._appeler("fonctions_lire");
          const nouvelle = (r.fonctions || []).find((x) => x.cle === f.cle);
          fini = !r.rechargement && !!nouvelle && nouvelle.active === active;
        } catch (e) {
          fini = false;          // l'intégration est en cours de rechargement : on réessaie
        }
      }
      this._occupe = false;
      if (!fini) {
        this._message = T("Le rechargement prend plus de temps que prévu. Rechargez la page dans un instant.");
        this._erreur = true;
        this._afficher();
        return;
      }
      garderMessage(messageChangement(f, active, f.active));
      window.location.reload();
    }
  }

  if (!customElements.get("chauffage-fonctions")) {
    customElements.define("chauffage-fonctions", ChauffageFonctionsCarte);
  }
  window.customCards = window.customCards || [];
  window.customCards.push({type: "chauffage-fonctions", name: "Warm Spell (Redoux) : fonctions / features",
    description: "Fonctions facultatives. Optional features."});
}

if (typeof module !== "undefined" && module.exports) {
  module.exports = {segmentsGras, lignesMarkdown, messageChangement, reglagesDeSaisie, saisieInitiale, TEXTE_AIDE, TEXTE_RECHARGEMENT, CLE_MESSAGE, ATTENTE_MAX_MS};
}
