// Accueil : saisie du code du quiz, puis redirection vers /<code>.
document.getElementById("code").addEventListener("submit", (e) => {
  e.preventDefault();
  const slug = document.getElementById("slug").value.trim().toLowerCase().replace(/[^a-z0-9-]/g, "");
  if (slug) location.href = "/" + slug;
});
