export const fetchAiSummary = async (apiService, sessionId) => {
  if (!apiService || typeof apiService.getAiSummary !== "function") {
    throw new Error("AI summary service unavailable");
  }
  return apiService.getAiSummary(sessionId);
};
