// Code court de l'écran formateur : une fois accepté, un cookie de 7 jours ouvre /animer/<slug>.
const form = document.getElementById("code-hote");
const err = document.getElementById("err");
form.addEventListener("submit", async (e) => {
  e.preventDefault();
  const res = await fetch(`/animer/${document.body.dataset.slug}/code`, {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ code: document.getElementById("code").value }),
  });
  if (res.ok) return location.reload();
  const data = await res.json().catch(() => ({}));
  err.textContent = data.erreur || "Code refusé.";
  err.hidden = false;
});
