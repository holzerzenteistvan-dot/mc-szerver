(() => {
  const form = document.getElementById("login-form");
  const passwordInput = document.getElementById("admin-password");
  const message = document.getElementById("login-message");
  const toggle = document.getElementById("pw-toggle");
  const submitButton = form.querySelector('button[type="submit"]');

  const setMessage = (text, isError = false) => {
    message.textContent = text;
    message.classList.toggle("error", isError);
  };

  if (toggle) {
    toggle.addEventListener("click", () => {
      const show = passwordInput.type === "password";
      passwordInput.type = show ? "text" : "password";
      toggle.setAttribute("aria-pressed", String(show));
      toggle.setAttribute("aria-label", show ? "Jelszó elrejtése" : "Jelszó megjelenítése");
    });
  }

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (submitButton.disabled) return;

    submitButton.disabled = true;
    setMessage("Belépés ellenőrzése…");
    try {
      const response = await fetch("/api/admin/login", {
        method: "POST",
        credentials: "same-origin",
        cache: "no-store",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ password: passwordInput.value })
      });
      const result = await response.json().catch(() => ({}));
      if (!response.ok) {
        throw new Error(result.detail || "Sikertelen belépés.");
      }

      passwordInput.value = "";
      setMessage("Sikeres belépés. Az adminfelület megnyitása…");
      window.location.replace("/admin");
    } catch (error) {
      setMessage(error.message || "Nem sikerült bejelentkezni.", true);
      passwordInput.focus();
    } finally {
      submitButton.disabled = false;
    }
  });
})();
