const STATUS_MESSAGES = {
  401: "Your session has expired. Please sign in again.",
  403: "You do not have permission to perform this action.",
  404: "The requested record could not be found.",
  409: "This change conflicts with linked or recently updated data.",
  422: "Some submitted values are invalid. Review the form and try again.",
  500: "The server could not complete the request. Please try again.",
};

export function formatApiError(error, fallback = "Unable to complete the request.") {
  if (!error) return fallback;
  if (error.isNetworkError || error.name === "TypeError") {
    return "Solace cannot reach the server. Check that the backend is running and try again.";
  }
  if (typeof error.message === "string" && error.message.trim() && error.hasServerDetail) {
    return error.message.trim();
  }
  return STATUS_MESSAGES[error.status] || error.message || fallback;
}
