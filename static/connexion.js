// Mode "motdepasse" : connexion et déconnexion du formateur. L'envoi est en JSON, seul accepté par le serveur.
async function envoyer(chemin, corps) {
  return fetch(chemin, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(corps) });
}
document.getElementById("connexion")?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const res = await envoyer("/ecran/connexion", { motdepasse: document.getElementById("motdepasse").value });
  if (res.ok) return location.replace("/ecran/");
  const data = await res.json().catch(() => ({}));
  const err = document.getElementById("err");
  err.textContent = data.erreur || "Connexion refusée.";
  err.hidden = false;
});
// Sur l'écran projeté, le bouton vit dans la barre des commandes : son clic n'est pas une commande du quiz.
document.getElementById("deconnexion")?.addEventListener("click", (e) => e.stopPropagation());
document.getElementById("deconnexion")?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const res = await envoyer("/ecran/deconnexion", {});
  if (res.ok) location.replace("/ecran/connexion");
});
