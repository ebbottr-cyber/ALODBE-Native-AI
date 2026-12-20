// ALODBE uzaktan giriş: şifre /api/login'e gönderilir, sunucu HttpOnly oturum çerezi verir.
const form = document.getElementById("login-form");
const error = document.getElementById("login-error");
const button = document.getElementById("login-btn");

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  button.disabled = true;
  error.classList.add("hidden");
  try {
    const response = await fetch("/api/login", {
      method: "POST",
      headers: { "X-ALODBE": "1", "Content-Type": "application/json" },
      body: JSON.stringify({ password: document.getElementById("password").value }),
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.detail || `Hata ${response.status}`);
    location.href = "/";
  } catch (err) {
    error.textContent = err.message;
    error.classList.remove("hidden");
    document.getElementById("password").value = "";
  } finally {
    button.disabled = false;
  }
});
