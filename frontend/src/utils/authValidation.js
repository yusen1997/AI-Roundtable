export function validateRegistration(username, password, confirmPassword, messages = {}) {
  if (!username.trim()) return messages.usernameRequired || "Username is required.";
  if (password.length < 6) {
    return messages.passwordTooShort || "Password must contain at least 6 characters.";
  }
  if (password !== confirmPassword) {
    return messages.passwordMismatch || "Password confirmation does not match.";
  }
  return "";
}
