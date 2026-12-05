import { useEffect, useMemo, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import {
  Sparkles,
  LayoutDashboard,
  FolderGit2,
  Bot,
  FileText,
  Plus,
  Search,
  UserRound,
  LogOut,
  GitBranch,
  ArrowUpRight,
  LoaderCircle,
  X,
  Trash2,
  RefreshCw,
  ArrowLeft,
  Send,
  Download,
  MessageSquare,
  AlertCircle,
  CheckCircle2,
  Code2,
  BookOpen,
  History,
  WandSparkles,
  Users,
  UserMinus,
} from "lucide-react";

import {
  getProjects,
  createProject,
  deleteProject,
  syncProject,
  getProject,
  getProjectBrief,
  askProjectQuestion,
  analyzeProjectImpact,
  getProjectChats,
  getConversation,
  downloadProjectExport,
  getUsers,
  assignProjectToUser,
  removeProjectAssignment,
} from "./api";

import "./Dashboard.css";

const NAV = [
  { name: "Dashboard", icon: LayoutDashboard },
  { name: "Projects", icon: FolderGit2 },
  { name: "AI Assistant", icon: Bot },
  { name: "Documentation", icon: FileText },
];

// Keep summary labels consistent across the dashboard and project details.
function getSummaryScopeLabel(scope) {
  const labels = {
    project: "Project",
    module: "Module",
    file: "File",
  };

  return labels[scope] || "Summary";
}

function getSummaryTitle(summary) {
  const targetName = String(summary?.target_name || "").trim();

  if (summary?.scope === "project" || targetName.toLowerCase() === "project_overview") {
    return "Project Overview";
  }

  if (summary?.scope === "file") {
    return targetName || "Source file";
  }

  return targetName
    .replace(/[_-]+/g, " ")
    .replace(/\s+/g, " ")
    .trim()
    .replace(/\b\w/g, (character) => character.toUpperCase()) || "Functional Area";
}

function getSummaryMarkdown(summary) {
  const content = String(summary?.summary_text || "");
  const title = getSummaryTitle(summary).toLowerCase();
  const heading = content.match(/^\s*#\s+(.+?)\s*(?:\r?\n|$)/);

  if (heading && heading[1].trim().toLowerCase() === title) {
    return content.slice(heading[0].length).trimStart();
  }

  return content;
}

function Status({ value }) {
  return (
    <span className={`project-status ${value || "pending"}`}>
      {value || "pending"}
    </span>
  );
}

function Dashboard({ user, onLogout }) {
  const [activeTab, setActiveTab] = useState("Dashboard");
  const [projects, setProjects] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [search, setSearch] = useState("");

  // Admin user management
  const [users, setUsers] = useState([]);
  const [usersLoading, setUsersLoading] = useState(false);
  const [usersError, setUsersError] = useState("");
  const [assignmentSelections, setAssignmentSelections] = useState({});
  const [assignmentBusy, setAssignmentBusy] = useState("");
  const [expandedUserId, setExpandedUserId] = useState(null);

  const [showForm, setShowForm] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [formError, setFormError] = useState("");

  const [projectForm, setProjectForm] = useState({
    name: "",
    repo_url: "",
    branch: "main",
    access_token: "",
  });

  const [selectedProject, setSelectedProject] = useState(null);
  const [projectDetails, setProjectDetails] = useState(null);
  const [summaries, setSummaries] = useState([]);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState("");
  const [syncing, setSyncing] = useState(false);

  const [question, setQuestion] = useState("");
  const [asking, setAsking] = useState(false);
  const [answer, setAnswer] = useState(null);
  const [assistantError, setAssistantError] = useState("");
  const [conversationId, setConversationId] = useState(null);

  const [history, setHistory] = useState([]);
  const [showHistory, setShowHistory] = useState(false);

  const [impactText, setImpactText] = useState("");
  const [impactResult, setImpactResult] = useState(null);
  const [analyzingImpact, setAnalyzingImpact] = useState(false);

  const [exporting, setExporting] = useState("");
  const [docError, setDocError] = useState("");
  const [docView, setDocView] = useState("business");

  const isAdmin = user?.role === "admin";
  const firstName = user?.email?.split("@")[0] || "User";
  const currentProject = projectDetails || selectedProject;
  const navItems = isAdmin
    ? [...NAV, { name: "User Management", icon: Users }]
    : NAV;

  // Load users (admin only)
  const loadUsers = async () => {
    if (!isAdmin) return;
    setUsersLoading(true);
    setUsersError("");

    try {
      const data = await getUsers();
      setUsers(Array.isArray(data) ? data : []);
    } catch (e) {
      setUsersError(e.message);
    } finally {
      setUsersLoading(false);
    }
  };

  const handleAssignProject = async (targetUser) => {
    const projectId = Number(assignmentSelections[targetUser.id]);
    if (!projectId) return;

    const key = `${targetUser.id}-${projectId}`;
    setAssignmentBusy(key);
    setUsersError("");

    try {
      await assignProjectToUser(projectId, targetUser.id);
      await loadUsers();
      setAssignmentSelections((old) => ({ ...old, [targetUser.id]: "" }));
    } catch (e) {
      setUsersError(e.message);
    } finally {
      setAssignmentBusy("");
    }
  };

  const handleRemoveAssignment = async (targetUser, projectId) => {
    const key = `${targetUser.id}-${projectId}`;
    if (
      !window.confirm(`Remove ${targetUser.email}'s access to this project?`)
    ) {
      return;
    }

    setAssignmentBusy(key);
    setUsersError("");

    try {
      await removeProjectAssignment(projectId, targetUser.id);
      await loadUsers();
    } catch (e) {
      setUsersError(e.message);
    } finally {
      setAssignmentBusy("");
    }
  };

  // Load projects
  const loadProjects = async () => {
    setLoading(true);
    setError("");

    try {
      const data = await getProjects();
      setProjects(Array.isArray(data) ? data : []);
    } catch (e) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadProjects();
  }, []);

  // Open project
  const openProject = async (project, tab = "Projects") => {
    setSelectedProject(project);
    setActiveTab(tab);
    setDetailLoading(true);
    setDetailError("");
    setAnswer(null);
    setImpactResult(null);
    setConversationId(null);

    try {
      const [details, brief] = await Promise.all([
        getProject(project.id),
        getProjectBrief(project.id),
      ]);

      setProjectDetails(details);
      setSummaries(Array.isArray(brief) ? brief : []);
    } catch (e) {
      setDetailError(e.message);
    } finally {
      setDetailLoading(false);
    }
  };

  // Refresh project
  const refreshCurrentProject = async () => {
    if (!selectedProject) return;
    await openProject(selectedProject, activeTab);
  };

  // Clear selected project
  const clearSelectedProject = () => {
    setSelectedProject(null);
    setProjectDetails(null);
    setSummaries([]);
    setAnswer(null);
    setImpactResult(null);
    setConversationId(null);
    setHistory([]);
    setAssistantError("");
    setDetailError("");
  };

  // Navigation
  const navigate = (tab) => {
    clearSelectedProject();
    setActiveTab(tab);
    setSearch("");
    if (tab === "User Management" && isAdmin) {
      loadUsers();
    }
  };

  // Create project
  const handleCreateProject = async (e) => {
    e.preventDefault();

    setSubmitting(true);
    setFormError("");

    try {
      const created = await createProject({
        ...projectForm,
        branch: projectForm.branch || "main",
        access_token: projectForm.access_token || null,
      });

      setProjects((old) => [created, ...old]);

      setProjectForm({
        name: "",
        repo_url: "",
        branch: "main",
        access_token: "",
      });

      setShowForm(false);
      setActiveTab("Projects");
    } catch (e) {
      setFormError(e.message);
    } finally {
      setSubmitting(false);
    }
  };

  // Delete project
  const handleDelete = async (project) => {
    if (
      !window.confirm(
        `Permanently delete "${project.name}" and its related summaries and chat history?`,
      )
    )
      return;

    try {
      await deleteProject(project.id);

      setProjects((old) => old.filter((p) => p.id !== project.id));

      if (selectedProject?.id === project.id) {
        clearSelectedProject();
      }
    } catch (e) {
      window.alert(e.message);
    }
  };

  // Sync repository
  const handleSync = async () => {
    if (!selectedProject) return;

    setSyncing(true);
    setDetailError("");

    try {
      const updated = await syncProject(selectedProject.id);

      setProjectDetails(updated);

      setProjects((old) => old.map((p) => (p.id === updated.id ? updated : p)));
    } catch (e) {
      setDetailError(e.message);
    } finally {
      setSyncing(false);
    }
  };

  // Ask AI assistant
  const handleAsk = async (e) => {
    e.preventDefault();

    if (!selectedProject || !question.trim()) return;

    setAsking(true);
    setAssistantError("");

    try {
      const result = await askProjectQuestion(selectedProject.id, {
        question: question.trim(),
        conversation_id: conversationId,
        top_k: 8,
      });

      setConversationId(result.conversation_id);
      setAnswer(result);
      setQuestion("");
    } catch (e) {
      setAssistantError(e.message);
    } finally {
      setAsking(false);
    }
  };

  // Load chat history
  const loadHistory = async () => {
    if (!selectedProject) return;

    setShowHistory(true);

    try {
      setHistory(await getProjectChats(selectedProject.id));
    } catch (e) {
      setAssistantError(e.message);
    }
  };

  // Open previous conversation
  const openHistoryConversation = async (item) => {
    try {
      const conv = await getConversation(selectedProject.id, item.id);

      const lastAssistant = [...(conv.messages || [])]
        .reverse()
        .find((m) => m.role === "assistant");

      setConversationId(conv.id);

      if (lastAssistant) {
        let evidenceData = {};

        try {
          evidenceData = JSON.parse(lastAssistant.evidence_json || "{}");
        } catch {}

        setAnswer({
          answer: lastAssistant.content,
          ...evidenceData,
          conversation_id: conv.id,
        });
      } else {
        setAnswer(null);
      }

      setShowHistory(false);
    } catch (e) {
      setAssistantError(e.message);
    }
  };

  // Feature impact analysis
  const handleImpact = async (e) => {
    e.preventDefault();

    if (!selectedProject || !impactText.trim()) return;

    setAnalyzingImpact(true);
    setAssistantError("");
    setImpactResult(null);

    try {
      const result = await analyzeProjectImpact(selectedProject.id, {
        proposed_change: impactText.trim(),
        top_k: 8,
      });

      setImpactResult(result);
    } catch (e) {
      setAssistantError(e.message);
    } finally {
      setAnalyzingImpact(false);
    }
  };

  // Export documentation
  const handleExport = async (format) => {
    if (!selectedProject) return;

    setExporting(format);
    setDocError("");

    try {
      await downloadProjectExport(selectedProject.id, format);
    } catch (e) {
      setDocError(e.message);
    } finally {
      setExporting("");
    }
  };

  const filteredProjects = useMemo(
    () =>
      projects.filter((p) =>
        `${p.name} ${p.repo_url}`.toLowerCase().includes(search.toLowerCase()),
      ),
    [projects, search],
  );

  const businessSummaries = summaries.filter(
    (s) => s.scope === "project" || s.scope === "module",
  );

  const technicalSummaries = summaries.filter((s) => s.scope === "file");

  // Project selector
  const renderProjectPicker = (prompt) => (
    <section className="workspace-panel">
      <div className="panel-heading">
        <div>
          <h2>Select a project</h2>
          <p>{prompt}</p>
        </div>
      </div>

      {loading ? (
        <div className="dashboard-message">
          <LoaderCircle className="spin" />
          Loading projects...
        </div>
      ) : error ? (
        <div className="dashboard-message error-message">
          {error}
          <button onClick={loadProjects}>Retry</button>
        </div>
      ) : projects.length === 0 ? (
        <div className="empty-projects">
          <FolderGit2 size={30} />
          <h3>No projects connected</h3>
          <p>Connect a repository first.</p>
        </div>
      ) : (
        <div className="project-picker-grid">
          {projects.map((p) => (
            <button
              className="project-picker-card"
              key={p.id}
              onClick={() => openProject(p, activeTab)}
            >
              <FolderGit2 size={21} />

              <span>
                <strong>{p.name}</strong>
                <small>{p.repo_url}</small>
              </span>

              <Status value={p.ingestion_status} />
            </button>
          ))}
        </div>
      )}
    </section>
  );

  // Render documentation summaries
  const renderSummaries = (items, emptyText) =>
    items.length ? (
      <div className="summary-list">
        {items.map((s) => (
          <article
            className="summary-card"
            key={s.id || `${s.scope}-${s.target_name}`}
          >
            <div className="summary-card-top">
              <span className="summary-scope">{getSummaryScopeLabel(s.scope)}</span>
              {s.scope === "file" && <small>{s.target_name}</small>}
            </div>

            <h3>{getSummaryTitle(s)}</h3>

            <div className="markdown-content">
              <ReactMarkdown remarkPlugins={[remarkGfm]}>
                {s.summary_text || ""}
              </ReactMarkdown>
            </div>
          </article>
        ))}
      </div>
    ) : (
      <div className="empty-projects">
        <BookOpen size={28} />
        <h3>No summaries available</h3>
        <p>{emptyText}</p>
      </div>
    );

  return (
    <div className="dashboard-page">
      {/* NAVBAR */}
      <header className="dashboard-navbar">
        <div className="dashboard-brand">
          <img
            src="/functionai-logo.png"
            alt="Function.AI"
            className="dashboard-brand-logo"
          />
        </div>

        <nav className="dashboard-nav">
          {navItems.map(({ name, icon: Icon }) => (
            <button
              key={name}
              className={activeTab === name ? "nav-link active" : "nav-link"}
              onClick={() => navigate(name)}
            >
              <Icon size={17} />
              {name}
            </button>
          ))}
        </nav>

        <div className="dashboard-user">
          <div className="user-avatar">
            <UserRound size={18} />
          </div>

          <div className="user-info">
            <span>{firstName}</span>
            <small>{user?.role || "user"}</small>
          </div>

          <button className="logout-button" onClick={onLogout} title="Logout">
            <LogOut size={18} />
          </button>
        </div>
      </header>

      <main className="dashboard-content">
        {/* DASHBOARD */}
        {activeTab === "Dashboard" && (
          <>
            <div className="dashboard-welcome">
              <div>
                <div className="welcome-eyebrow">YOUR WORKSPACE</div>

                <h1>Welcome</h1>
              </div>

              {isAdmin && (
                <button
                  className="connect-button"
                  onClick={() => setShowForm(true)}
                >
                  <Plus size={18} />
                  Connect Repository
                </button>
              )}
            </div>

            <section className="dashboard-stats">
              <div className="stat-card">
                <div className="stat-icon mint">
                  <FolderGit2 size={20} />
                </div>

                <span>Total Projects</span>
                <strong>{projects.length}</strong>
                <small>Connected repositories</small>
              </div>

              <div className="stat-card">
                <div className="stat-icon blue">
                  <GitBranch size={20} />
                </div>

                <span>Completed Analysis</span>
                <strong>
                  {
                    projects.filter((p) => p.ingestion_status === "completed")
                      .length
                  }
                </strong>
                <small>Repositories analysed</small>
              </div>
            </section>

            <section className="projects-section">
              <div className="section-heading">
                <div>
                  <h2>Recent Projects</h2>
                  <p>Your connected repositories.</p>
                </div>

                <button
                  className="add-project-button"
                  onClick={() => navigate("Projects")}
                >
                  View all projects
                  <ArrowUpRight size={16} />
                </button>
              </div>

              {loading ? (
                <div className="dashboard-message">
                  <LoaderCircle className="spin" />
                  Loading projects...
                </div>
              ) : error ? (
                <div className="dashboard-message error-message">
                  {error}
                  <button onClick={loadProjects}>Retry</button>
                </div>
              ) : projects.length ? (
                <div className="project-grid">
                  {projects.map((p) => (
                    <ProjectCard
                      key={p.id}
                      project={p}
                      onOpen={() => openProject(p)}
                      onDelete={() => handleDelete(p)}
                      isAdmin={isAdmin}
                    />
                  ))}
                </div>
              ) : (
                <EmptyProjects
                  onAdd={() => setShowForm(true)}
                  isAdmin={isAdmin}
                />
              )}
            </section>
          </>
        )}

        {/* USER MANAGEMENT (ADMIN ONLY) */}
        {activeTab === "User Management" && isAdmin && (
          <section className="user-management-page">
            <div className="dashboard-welcome user-management-heading">
              <div>
                <div className="welcome-eyebrow">ADMINISTRATION</div>
                <h1>User Management</h1>
                <p>
                  Manage employee access to the repositories connected to
                  FunctionAI.
                </p>
              </div>
              <button
                type="button"
                className="secondary-action-button"
                onClick={() => {
                  loadUsers();
                  loadProjects();
                }}
                disabled={usersLoading}
              >
                <RefreshCw size={15} className={usersLoading ? "spin" : ""} />
                Refresh
              </button>
            </div>

            <div className="user-management-stats">
              <article className="user-stat-card">
                <span className="user-stat-icon">
                  <Users size={19} />
                </span>
                <div>
                  <small>Registered employees</small>
                  <strong>
                    {users.filter((u) => u.role !== "admin").length}
                  </strong>
                </div>
              </article>
              <article className="user-stat-card">
                <span className="user-stat-icon">
                  <FolderGit2 size={19} />
                </span>
                <div>
                  <small>Connected projects</small>
                  <strong>{projects.length}</strong>
                </div>
              </article>
              <article className="user-stat-card">
                <span className="user-stat-icon">
                  <CheckCircle2 size={19} />
                </span>
                <div>
                  <small>Employees with access</small>
                  <strong>
                    {
                      users.filter(
                        (u) =>
                          u.role !== "admin" &&
                          (u.assigned_project_ids || []).length > 0,
                      ).length
                    }
                  </strong>
                </div>
              </article>
            </div>

            <div className="user-directory-header">
              <div>
                <h2>Employee directory</h2>
                <p>
                  Employees register themselves. You control which projects they
                  can access.
                </p>
              </div>
              <span className="user-count-pill">
                {users.filter((u) => u.role !== "admin").length} employees
              </span>
            </div>

            {usersError && (
              <div className="dashboard-message error-message">
                {usersError}
                <button onClick={loadUsers}>Retry</button>
              </div>
            )}

            {usersLoading ? (
              <div className="user-management-loading">
                <LoaderCircle className="spin" /> Loading employee accounts...
              </div>
            ) : users.filter((u) => u.role !== "admin").length === 0 ? (
              <div className="user-empty-state">
                <span>
                  <Users size={27} />
                </span>
                <h3>No employee accounts yet</h3>
                <p>
                  When employees sign up to FunctionAI, their accounts will
                  appear here. You can then assign projects to them.
                </p>
              </div>
            ) : (
              <div className="employee-directory">
                {users
                  .filter((u) => u.role !== "admin")
                  .map((targetUser) => {
                    const assignedIds = targetUser.assigned_project_ids || [];
                    const assignedProjects = projects.filter((project) =>
                      assignedIds.includes(project.id),
                    );
                    const availableProjects = projects.filter(
                      (project) => !assignedIds.includes(project.id),
                    );
                    const isExpanded = expandedUserId === targetUser.id;

                    return (
                      <article
                        className={`employee-card ${isExpanded ? "expanded" : ""}`}
                        key={targetUser.id}
                      >
                        <div className="employee-card-main">
                          <div className="employee-avatar">
                            <UserRound size={20} />
                          </div>
                          <div className="employee-identity">
                            <strong>{targetUser.email}</strong>
                            <span>
                              Employee account · User #{targetUser.id}
                            </span>
                          </div>
                          <div className="employee-access-summary">
                            <strong>{assignedProjects.length}</strong>
                            <span>
                              {assignedProjects.length === 1
                                ? "project assigned"
                                : "projects assigned"}
                            </span>
                          </div>
                          <button
                            type="button"
                            className={
                              isExpanded
                                ? "manage-projects-button active"
                                : "manage-projects-button"
                            }
                            onClick={() =>
                              setExpandedUserId(
                                isExpanded ? null : targetUser.id,
                              )
                            }
                          >
                            {isExpanded ? "Done" : "Manage projects"}
                            <ArrowUpRight size={15} />
                          </button>
                        </div>

                        <div className="employee-project-preview">
                          {assignedProjects.length ? (
                            assignedProjects.map((project) => (
                              <span
                                className="employee-project-chip"
                                key={project.id}
                              >
                                <FolderGit2 size={13} />
                                {project.name}
                              </span>
                            ))
                          ) : (
                            <span className="no-access-label">
                              No projects assigned yet
                            </span>
                          )}
                        </div>

                        {isExpanded && (
                          <div className="employee-project-manager">
                            <div className="employee-project-manager-title">
                              <div>
                                <strong>Project access</strong>
                                <p>
                                  Select which repositories this employee can
                                  access.
                                </p>
                              </div>
                            </div>
                            {assignedProjects.length > 0 && (
                              <div className="assigned-project-list">
                                {assignedProjects.map((project) => {
                                  const key = `${targetUser.id}-${project.id}`;
                                  return (
                                    <div
                                      className="assigned-project-row"
                                      key={project.id}
                                    >
                                      <span>
                                        <FolderGit2 size={16} />
                                        {project.name}
                                      </span>
                                      <button
                                        type="button"
                                        className="remove-assignment-button"
                                        disabled={assignmentBusy === key}
                                        onClick={() =>
                                          handleRemoveAssignment(
                                            targetUser,
                                            project.id,
                                          )
                                        }
                                      >
                                        {assignmentBusy === key ? (
                                          <LoaderCircle
                                            size={14}
                                            className="spin"
                                          />
                                        ) : (
                                          <UserMinus size={14} />
                                        )}
                                        Remove access
                                      </button>
                                    </div>
                                  );
                                })}
                              </div>
                            )}
                            <div className="assign-project-row">
                              <select
                                value={
                                  assignmentSelections[targetUser.id] || ""
                                }
                                onChange={(e) =>
                                  setAssignmentSelections((old) => ({
                                    ...old,
                                    [targetUser.id]: e.target.value,
                                  }))
                                }
                                disabled={availableProjects.length === 0}
                              >
                                <option value="">
                                  {availableProjects.length
                                    ? "Choose a project to assign"
                                    : "All projects are already assigned"}
                                </option>
                                {availableProjects.map((project) => (
                                  <option key={project.id} value={project.id}>
                                    {project.name}
                                  </option>
                                ))}
                              </select>
                              <button
                                type="button"
                                className="connect-button"
                                disabled={
                                  !assignmentSelections[targetUser.id] ||
                                  assignmentBusy ===
                                    `${targetUser.id}-${Number(assignmentSelections[targetUser.id])}`
                                }
                                onClick={() => handleAssignProject(targetUser)}
                              >
                                <Plus size={15} /> Assign project
                              </button>
                            </div>
                          </div>
                        )}
                      </article>
                    );
                  })}
              </div>
            )}
          </section>
        )}

        {/* PROJECTS */}
        {activeTab === "Projects" && !selectedProject && (
          <>
            <div className="dashboard-welcome">
              <div>
                <div className="welcome-eyebrow">REPOSITORY WORKSPACE</div>

                <h1>Your Projects</h1>
                <p>Connect, search and manage your application repositories.</p>
              </div>

              {isAdmin && (
                <button
                  className="connect-button"
                  onClick={() => setShowForm(true)}
                >
                  <Plus size={18} />
                  Connect Repository
                </button>
              )}
            </div>

            <section className="projects-section">
              <div className="section-heading">
                <div>
                  <h2>All Projects ({projects.length})</h2>
                  <p>Select a repository to explore its functionality.</p>
                </div>

                <div className="project-actions">
                  <div className="project-search">
                    <Search size={17} />

                    <input
                      placeholder="Search projects..."
                      value={search}
                      onChange={(e) => setSearch(e.target.value)}
                    />
                  </div>
                </div>
              </div>

              {loading ? (
                <div className="dashboard-message">
                  <LoaderCircle className="spin" />
                  Loading projects...
                </div>
              ) : error ? (
                <div className="dashboard-message error-message">
                  {error}
                  <button onClick={loadProjects}>Retry</button>
                </div>
              ) : filteredProjects.length ? (
                <div className="project-grid">
                  {filteredProjects.map((p) => (
                    <ProjectCard
                      key={p.id}
                      project={p}
                      onOpen={() => openProject(p)}
                      onDelete={() => handleDelete(p)}
                      isAdmin={isAdmin}
                    />
                  ))}
                </div>
              ) : (
                <EmptyProjects
                  onAdd={() => setShowForm(true)}
                  isAdmin={isAdmin}
                />
              )}
            </section>
          </>
        )}

        {/* PROJECT DETAILS */}
        {activeTab === "Projects" && selectedProject && (
          <ProjectDetails
            project={currentProject}
            summaries={summaries}
            loading={detailLoading}
            error={detailError}
            onBack={clearSelectedProject}
            onRefresh={refreshCurrentProject}
            onSync={handleSync}
            syncing={syncing}
            onOpenDocs={() => setActiveTab("Documentation")}
          />
        )}

        {/* AI ASSISTANT PROJECT SELECTION */}
        {activeTab === "AI Assistant" &&
          !selectedProject &&
          renderProjectPicker(
            "Choose which repository you want to ask questions about.",
          )}

        {/* AI ASSISTANT */}
        {activeTab === "AI Assistant" && selectedProject && (
          <>
            <button
              className="back-project-button"
              onClick={() => navigate("Projects")}
            >
              <ArrowLeft size={17} />
              Back to Projects
            </button>
            <div className="dashboard-welcome">
              <div>
                <div className="welcome-eyebrow">
                  <Bot size={14} />
                  CODEBASE Q&A
                </div>

                <h1>AI Assistant</h1>

                <p>
                  Ask functional questions about{" "}
                  <strong>{selectedProject.name}</strong>.
                </p>
              </div>

              <button className="secondary-action-button" onClick={loadHistory}>
                <History size={16} />
                Chat history
              </button>
            </div>

            {detailError && (
              <div className="dashboard-message error-message">
                {detailError}
              </div>
            )}

            <section className="workspace-panel">
              <div className="assistant-project-strip">
                <FolderGit2 size={18} />
                <strong>{selectedProject.name}</strong>
                <Status value={currentProject?.ingestion_status} />

                <button onClick={clearSelectedProject}>
                  <ArrowLeft size={15} />
                  Change project
                </button>
              </div>

              <div className="assistant-intro">
                <div className="assistant-big-icon">
                  <WandSparkles size={25} />
                </div>

                <h2>Ask your codebase</h2>
                <p>
                  Ask about features, workflows, business rules, APIs or how a
                  function works.
                </p>
              </div>

              {answer && <AnswerPanel result={answer} />}

              {assistantError && (
                <div className="inline-error">
                  <AlertCircle size={17} />
                  {assistantError}
                </div>
              )}

              <form className="assistant-input-form" onSubmit={handleAsk}>
                <textarea
                  value={question}
                  onChange={(e) => setQuestion(e.target.value)}
                  placeholder="e.g. What happens when a user clicks the checkout button?"
                  rows={3}
                />

                <button
                  className="connect-button"
                  disabled={asking || !question.trim()}
                >
                  {asking ? (
                    <LoaderCircle className="spin" />
                  ) : (
                    <Send size={17} />
                  )}
                  Ask
                </button>
              </form>
            </section>

            {/* IMPACT ANALYSIS */}
            <section className="workspace-panel impact-panel">
              <div className="panel-heading">
                <div>
                  <h2>Feature Impact Analysis</h2>
                  <p>
                    Describe a proposed change to discover potentially affected
                    areas.
                  </p>
                </div>
              </div>

              <form onSubmit={handleImpact}>
                <textarea
                  value={impactText}
                  onChange={(e) => setImpactText(e.target.value)}
                  rows={3}
                  placeholder="e.g. Add Google login to the application..."
                />

                <button
                  className="secondary-action-button"
                  disabled={analyzingImpact || !impactText.trim()}
                >
                  {analyzingImpact ? (
                    <LoaderCircle className="spin" />
                  ) : (
                    <Sparkles size={16} />
                  )}
                  Analyse impact
                </button>
              </form>

              {impactResult && <ImpactPanel result={impactResult} />}
            </section>
          </>
        )}

        {/* DOCUMENTATION PROJECT SELECTION */}
        {activeTab === "Documentation" &&
          !selectedProject &&
          renderProjectPicker(
            "Choose a repository to view its business and technical documentation.",
          )}

        {/* DOCUMENTATION */}
        {activeTab === "Documentation" && selectedProject && (
          <>
            <div className="dashboard-welcome">
              <div>
                <button
                  type="button"
                  className="back-project-button"
                  onClick={() => {
                    clearSelectedProject();
                    setActiveTab("Documentation");
                  }}
                >
                  <ArrowLeft size={17} />
                  Back to Documents
                </button>
                <div className="welcome-eyebrow">FUNCTIONAL DOCUMENTATION</div>

                <h1>Documentation</h1>

                <p>
                  Understand {selectedProject.name} from a business and
                  technical perspective.
                </p>
              </div>

              <div className="export-actions">
                <button
                  className="secondary-action-button"
                  disabled={!!exporting}
                  onClick={() => handleExport("pdf")}
                >
                  <Download size={16} />
                  {exporting === "pdf" ? "Preparing PDF..." : "PDF"}
                </button>

                <button
                  className="connect-button"
                  disabled={!!exporting}
                  onClick={() => handleExport("docx")}
                >
                  <Download size={16} />
                  {exporting === "docx" ? "Preparing Word..." : "Word"}
                </button>
              </div>
            </div>

            {docError && (
              <div className="inline-error">
                <AlertCircle size={17} />
                {docError}
              </div>
            )}

            <section className="workspace-panel">
              <div className="assistant-project-strip">
                <FolderGit2 size={18} />
                <strong>{selectedProject.name}</strong>
                <Status value={currentProject?.ingestion_status} />

                <button onClick={clearSelectedProject}>
                  <ArrowLeft size={15} />
                  Change project
                </button>
              </div>

              <div className="documentation-tabs">
                <button
                  className={docView === "business" ? "selected" : ""}
                  onClick={() => setDocView("business")}
                >
                  <BookOpen size={16} />
                  Business Documentation
                </button>

                <button
                  className={docView === "technical" ? "selected" : ""}
                  onClick={() => setDocView("technical")}
                >
                  <Code2 size={16} />
                  Technical Documentation
                </button>
              </div>

              {detailLoading ? (
                <div className="dashboard-message">
                  <LoaderCircle className="spin" />
                  Loading documentation...
                </div>
              ) : detailError ? (
                <div className="dashboard-message error-message">
                  {detailError}
                  <button onClick={refreshCurrentProject}>Retry</button>
                </div>
              ) : docView === "business" ? (
                <>
                  <div className="doc-intro">
                    <h2>Application functionality</h2>
                    <p>
                      Project and module-level summaries intended for managers
                      and business analysts.
                    </p>
                  </div>

                  {renderSummaries(
                    businessSummaries,
                    "Project and module summaries will appear here after repository ingestion completes.",
                  )}
                </>
              ) : (
                <>
                  <div className="doc-intro">
                    <h2>Implementation details</h2>
                    <p>
                      File-level summaries for developers who need to trace
                      functionality to source files.
                    </p>
                  </div>

                  {renderSummaries(
                    technicalSummaries,
                    "File-level summaries are not available yet.",
                  )}
                </>
              )}
            </section>
          </>
        )}
      </main>

      {/* CONNECT REPOSITORY MODAL */}
      {showForm && (
        <div className="modal-overlay" onClick={() => setShowForm(false)}>
          <div className="project-modal" onClick={(e) => e.stopPropagation()}>
            <div className="modal-heading">
              <div>
                <h2>Connect Repository</h2>
                <p>Add a GitHub or GitLab repository to your workspace.</p>
              </div>

              <button
                className="modal-close"
                onClick={() => setShowForm(false)}
              >
                <X size={20} />
              </button>
            </div>

            <form onSubmit={handleCreateProject}>
              <label>Project Name</label>
              <input
                name="name"
                value={projectForm.name}
                onChange={(e) =>
                  setProjectForm({
                    ...projectForm,
                    name: e.target.value,
                  })
                }
                placeholder="e.g. My Application"
                required
              />

              <label>Repository URL</label>
              <input
                name="repo_url"
                type="url"
                value={projectForm.repo_url}
                onChange={(e) =>
                  setProjectForm({
                    ...projectForm,
                    repo_url: e.target.value,
                  })
                }
                placeholder="https://github.com/username/repository"
                required
              />

              <label>Branch</label>
              <input
                name="branch"
                value={projectForm.branch}
                onChange={(e) =>
                  setProjectForm({
                    ...projectForm,
                    branch: e.target.value,
                  })
                }
                placeholder="main"
              />

              <label>
                Personal Access Token <span>(optional)</span>
              </label>
              <input
                name="access_token"
                type="password"
                value={projectForm.access_token}
                onChange={(e) =>
                  setProjectForm({
                    ...projectForm,
                    access_token: e.target.value,
                  })
                }
                placeholder="For private repositories"
              />

              {formError && <p className="form-error">{formError}</p>}

              <button
                type="submit"
                className="connect-button modal-submit"
                disabled={submitting}
              >
                {submitting ? "Connecting..." : "Connect Repository"}
              </button>
            </form>
          </div>
        </div>
      )}

      {/* CHAT HISTORY MODAL */}
      {showHistory && (
        <div className="modal-overlay" onClick={() => setShowHistory(false)}>
          <div
            className="project-modal history-modal"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="modal-heading">
              <div>
                <h2>Chat History</h2>
                <p>Previous conversations for this project.</p>
              </div>

              <button
                className="modal-close"
                onClick={() => setShowHistory(false)}
              >
                <X size={20} />
              </button>
            </div>

            {history.length ? (
              history.map((item) => (
                <button
                  className="history-item"
                  key={item.id}
                  onClick={() => openHistoryConversation(item)}
                >
                  <MessageSquare size={17} />
                  <span>{item.title}</span>
                  <small>
                    {new Date(item.created_at).toLocaleDateString()}
                  </small>
                </button>
              ))
            ) : (
              <p className="muted-text">No conversations yet.</p>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

// PROJECT CARD
function ProjectCard({ project, onOpen, onDelete, isAdmin }) {
  return (
    <article className="project-card">
      <div className="project-card-top">
        <div className="project-repo-icon">
          <GitBranch size={21} />
        </div>
        <Status value={project.ingestion_status} />
      </div>

      <h3>{project.name}</h3>
      <p className="project-repo-url">{project.repo_url}</p>

      <div className="project-card-footer">
        <span>
          <GitBranch size={14} />
          {project.branch || "main"}
        </span>

        <div className="project-card-actions">
          {isAdmin && (
            <button
              className="delete-project-button"
              title="Delete project"
              onClick={onDelete}
            >
              <Trash2 size={17} />
            </button>
          )}

          <button
            className="open-project-button"
            title="Open project"
            onClick={onOpen}
          >
            <ArrowUpRight size={18} />
          </button>
        </div>
      </div>
    </article>
  );
}

// EMPTY PROJECTS
function EmptyProjects({ onAdd, isAdmin }) {
  return (
    <div className="empty-projects">
      <div className="empty-project-icon">
        <GitBranch size={28} />
      </div>

      <h3>No projects yet</h3>
      <p>Connect a repository to start understanding your application.</p>

      {isAdmin && (
        <button className="connect-button" onClick={onAdd}>
          <Plus size={17} />
          Connect Repository
        </button>
      )}
    </div>
  );
}

// PROJECT DETAILS
function ProjectDetails({
  project,
  summaries,
  loading,
  error,
  onBack,
  onRefresh,
  onSync,
  syncing,
  onOpenDocs,
}) {
  return (
    <section className="project-details-page">
      <button className="back-project-button" onClick={onBack}>
        <ArrowLeft size={17} />
        Back to Projects
      </button>

      <div className="detail-heading">
        <div>
          <div className="welcome-eyebrow">
            
          </div>

          <h1>{project?.name}</h1>
          <p>{project?.repo_url}</p>
        </div>

        <div className="detail-heading-actions">
          <button className="secondary-action-button" onClick={onRefresh}>
            <RefreshCw size={16} />
            Refresh
          </button>

          <button
            className="connect-button"
            onClick={onSync}
            disabled={syncing}
          >
            {syncing ? (
              <LoaderCircle className="spin" />
            ) : (
              <RefreshCw size={16} />
            )}
            Sync Repository
          </button>
        </div>
      </div>

      <div className="detail-overview-card">
        <div className="detail-overview-item">
          <span>Analysis status</span>
          <Status value={project?.ingestion_status} />
        </div>

        <div className="detail-overview-item">
          <span>Branch</span>
          <strong>
            <GitBranch size={15} />
            {project?.branch || "main"}
          </strong>
        </div>

        <div className="detail-overview-item">
          <span>Latest commit</span>
          <strong>
            {project?.last_commit_sha?.slice(0, 12) || "Not available"}
          </strong>
        </div>
      </div>

      {project?.last_error && (
        <div className="inline-error">
          <AlertCircle size={17} />
          {project.last_error}
        </div>
      )}

      {loading ? (
        <div className="dashboard-message">
          <LoaderCircle className="spin" />
          Loading project analysis...
        </div>
      ) : error ? (
        <div className="dashboard-message error-message">
          {error}
          <button onClick={onRefresh}>Retry</button>
        </div>
      ) : (
        <section className="functional-summary-section">
          <div className="detail-section-heading">
            <div>
              <h2>Functional Overview</h2>
              <p>Project and module summaries.</p>
            </div>

            <button className="secondary-action-button" onClick={onOpenDocs}>
              View Documentation
              <ArrowUpRight size={15} />
            </button>
          </div>

          {summaries.filter((s) => s.scope !== "file").length ? (
            <div className="summary-list">
              {summaries
                .filter((s) => s.scope !== "file")
                .map((s) => (
                  <article className="summary-card" key={s.id || s.target_name}>
                    <span className="summary-scope">{getSummaryScopeLabel(s.scope)}</span>
                    <h3>{getSummaryTitle(s)}</h3>
                    <div className="markdown-content">
                      <ReactMarkdown remarkPlugins={[remarkGfm]}>
                        {getSummaryMarkdown(s)}
                      </ReactMarkdown>
                    </div>
                  </article>
                ))}
            </div>
          ) : (
            <div className="empty-projects">
              <BookOpen size={27} />
              <h3>No functional summaries yet</h3>
              <p>Wait for ingestion to complete, then refresh this project.</p>
            </div>
          )}
        </section>
      )}
    </section>
  );
}

// AI ANSWER
function AnswerPanel({ result }) {
  const answerMarkdown = String(result.answer || "").replace(
    /\\([*_`])/g,
    "$1",
  );

  return (
    <div className="answer-panel">
      <div className="answer-title">
        <Sparkles size={18} />
        <strong>FunctionAI answer</strong>
      </div>

      <div className="answer-content">
        <ReactMarkdown remarkPlugins={[remarkGfm]}>
          {answerMarkdown}
        </ReactMarkdown>
      </div>

      {result.flow_steps?.length > 0 && (
        <div className="answer-subsection">
          <h4>Workflow</h4>
          <ol>
            {result.flow_steps.map((step, i) => (
              <li key={i}>{step}</li>
            ))}
          </ol>
        </div>
      )}

      {result.needs_developer_validation && (
        <div className="validation-note">
          <AlertCircle size={17} />
          <span>
            <strong>Developer validation recommended</strong>
            <br />
            {result.validation_reason}
          </span>
        </div>
      )}

      {result.evidence?.length > 0 && (
        <details className="evidence-details">
          <summary>View code evidence ({result.evidence.length})</summary>

          {result.evidence.map((ev) => (
            <div className="evidence-item" key={ev.id}>
              <strong>
                {ev.id} · {ev.file_path}
              </strong>

              <small>
                {ev.symbol_name} · {ev.symbol_type}
                {ev.start_line
                  ? ` · lines ${ev.start_line}-${ev.end_line || ev.start_line}`
                  : ""}
              </small>

              <pre>{ev.snippet}</pre>
            </div>
          ))}
        </details>
      )}
    </div>
  );
}

// IMPACT ANALYSIS RESULT
function ImpactPanel({ result }) {
  return (
    <div className="answer-panel impact-result">
      <div className="answer-title">
        <CheckCircle2 size={18} />
        <strong>Impact analysis</strong>
      </div>

      <p>{result.impact_summary}</p>

      {result.affected_areas?.length > 0 && (
        <>
          <h4>Affected areas</h4>
          <ul>
            {result.affected_areas.map((x, i) => (
              <li key={i}>{x}</li>
            ))}
          </ul>
        </>
      )}

      {result.flow_steps?.length > 0 && (
        <>
          <h4>Potential workflow impact</h4>
          <ol>
            {result.flow_steps.map((x, i) => (
              <li key={i}>{x}</li>
            ))}
          </ol>
        </>
      )}

      {result.needs_developer_validation && (
        <div className="validation-note">
          <AlertCircle size={17} />
          {result.validation_reason}
        </div>
      )}

      {result.evidence?.length > 0 && (
        <details className="evidence-details">
          <summary>Supporting code evidence ({result.evidence.length})</summary>

          {result.evidence.map((ev) => (
            <div className="evidence-item" key={ev.id}>
              <strong>
                {ev.id} · {ev.file_path}
              </strong>

              <small>{ev.symbol_name}</small>
              <pre>{ev.snippet}</pre>
            </div>
          ))}
        </details>
      )}
    </div>
  );
}

export default Dashboard;
