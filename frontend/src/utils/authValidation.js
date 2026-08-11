export function validateRegistration(username, password, confirmPassword) {
  if (!username.trim()) return "Username is required.\n用户名不能为空。";
  if (password.length < 6) {
    return "Password must contain at least 6 characters.\n密码长度至少为 6 位。";
  }
  if (password !== confirmPassword) {
    return "Password confirmation does not match.\n两次密码输入不一致。";
  }
  return "";
}
