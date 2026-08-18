import chatgptIcon from "../assets/models/chatgpt.svg";
import claudeIcon from "../assets/models/claude.ico";
import deepseekIcon from "../assets/models/deepseek.ico";
import doubaoIcon from "../assets/models/doubao.svg";
import geminiIcon from "../assets/models/gemini.svg";
import glmIcon from "../assets/models/glm.ico";
import kimiIcon from "../assets/models/kimi.ico";
import minimaxIcon from "../assets/models/minimax.ico";
import qwenIcon from "../assets/models/qwen.svg";

export const MODEL_ICONS = {
  deepseek: deepseekIcon,
  kimi: kimiIcon,
  moonshot: kimiIcon,
  doubao: doubaoIcon,
  qwen: qwenIcon,
  openai: chatgptIcon,
  chatgpt: chatgptIcon,
  gpt: chatgptIcon,
  gemini: geminiIcon,
  claude: claudeIcon,
  anthropic: claudeIcon,
  glm: glmIcon,
  "glm-5": glmIcon,
  minimax: minimaxIcon,
};

export function modelIcon(modelId) {
  return MODEL_ICONS[String(modelId || "").toLowerCase()] || "";
}

export function modelInitial(modelOrName) {
  if (typeof modelOrName === "string") {
    return modelOrName.trim().charAt(0).toUpperCase() || "AI";
  }
  return (
    modelOrName?.name?.trim().charAt(0).toUpperCase()
    || modelOrName?.id?.trim().charAt(0).toUpperCase()
    || "AI"
  );
}
