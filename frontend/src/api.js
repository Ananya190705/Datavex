
const API_BASE_URL = "http://127.0.0.1:8002";

async function apiRequest(endpoint, options = {}) {
  const token = localStorage.getItem("access_token");
  const isFormData = options.body instanceof FormData;

  const response = await fetch(`${API_BASE_URL}${endpoint}`, {
    ...options,
    headers: {
      ...(isFormData ? {} : { "Content-Type": "application/json" }),
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...options.headers,
    },
  });

  if (!response.ok) {
    const data = await response.json().catch(() => ({}));

    throw new Error(
      data.detail || data.message || `Request failed (${response.status})`,
    );
  }

  const contentType = response.headers.get("content-type") || "";

  if (contentType.includes("application/json")) {
    return response.json();
  }

  return response;
}


// --------------------------------------------------
// AUTHENTICATION
// --------------------------------------------------

export const loginUser = (email, password) =>
  apiRequest("/auth/login", {
    method: "POST",
    body: JSON.stringify({ email, password }),
  });

export const registerUser = (email, password) =>
  apiRequest("/auth/register", {
    method: "POST",
    body: JSON.stringify({ email, password }),
  });


// --------------------------------------------------
// PROJECT MANAGEMENT
// --------------------------------------------------

export const getProjects = () => apiRequest("/projects");

export const createProject = (projectData) =>
  apiRequest("/projects", {
    method: "POST",
    body: JSON.stringify(projectData),
  });

export const deleteProject = (projectId) =>
  apiRequest(`/projects/${projectId}`, {
    method: "DELETE",
  });

export const syncProject = (projectId) =>
  apiRequest(`/projects/${projectId}/sync`, {
    method: "POST",
  });

export const getProject = (projectId) =>
  apiRequest(`/projects/${projectId}`);

export const getProjectBrief = (projectId) =>
  apiRequest(`/projects/${projectId}/brief`);


// --------------------------------------------------
// USER MANAGEMENT (ADMIN)
// --------------------------------------------------

export const getUsers = () =>
  apiRequest("/auth/users");

export const assignProjectToUser = (projectId, userId) =>
  apiRequest(`/projects/${projectId}/assign`, {
    method: "POST",
    body: JSON.stringify({ user_id: userId }),
  });

export const removeProjectAssignment = (projectId, userId) =>
  apiRequest(`/projects/${projectId}/assign/${userId}`, {
    method: "DELETE",
  });


// --------------------------------------------------
// AI ASSISTANT
// --------------------------------------------------

export const askProjectQuestion = (projectId, payload) =>
  apiRequest(`/projects/${projectId}/assistant/ask`, {
    method: "POST",
    body: JSON.stringify(payload),
  });

export const analyzeProjectImpact = (projectId, payload) =>
  apiRequest(`/projects/${projectId}/assistant/impact`, {
    method: "POST",
    body: JSON.stringify(payload),
  });


// --------------------------------------------------
// CHAT HISTORY
// --------------------------------------------------

export const getProjectChats = (projectId, query = "") =>
  apiRequest(
    `/projects/${projectId}/chats${
      query ? `?q=${encodeURIComponent(query)}` : ""
    }`,
  );

export const getConversation = (projectId, conversationId) =>
  apiRequest(`/projects/${projectId}/chats/${conversationId}`);


// --------------------------------------------------
// DOCUMENTATION EXPORT
// --------------------------------------------------

export async function downloadProjectExport(
  projectId,
  format,
  moduleName = "",
) {
  const query = moduleName
    ? `?module=${encodeURIComponent(moduleName)}`
    : "";

  const response = await apiRequest(
    `/projects/${projectId}/export/${format}${query}`,
  );

  const blob = await response.blob();

  const disposition =
    response.headers.get("content-disposition") || "";

  const match = disposition.match(/filename="?([^"]+)"?/i);

  const filename =
    match?.[1] || `functionai-${projectId}.${format}`;

  const url = URL.createObjectURL(blob);

  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;

  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();

  URL.revokeObjectURL(url);
}
