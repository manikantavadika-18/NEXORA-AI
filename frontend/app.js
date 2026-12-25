/* ============================================================
   NEXORA AI — Desktop UI Client
   Your Intelligent AI Companion | THINK • LEARN • AUTOMATE
   Connects cleanly to the local FastAPI backend (zero innerHTML XSS).
   ============================================================ */

(() => {
  "use strict";

  const VIEW_META = {
    home: { title: "Home Dashboard", subtitle: "Overview of your personal AI workspace" },
    chat: { title: "AI Chat", subtitle: "Voice & text AI conversation" },
    voice: { title: "Voice Assistant", subtitle: "Live microphone conversation & waveform" },
    memory: { title: "Personal Memory", subtitle: "Persistent local SQLite personal memory" },
    tasks: { title: "Tasks", subtitle: "Create, prioritize & complete daily tasks" },
    calendar: { title: "Calendar", subtitle: "Organize your daily schedule" },
    reminders: { title: "Reminders", subtitle: "One-time & recurring reminder alerts" },
    notes: { title: "Notes", subtitle: "Capture & search personal notes" },
    expenses: { title: "Expense Tracker", subtitle: "Daily & monthly spending summaries" },
    study: { title: "Study Assistant", subtitle: "Subjects, tutor, quizzes, coding, interviews & planner" },
    career: { title: "Career Assistant", subtitle: "Placement readiness, resume, jobs, skills, interviews & projects" },
    automation: { title: "Automation Center", subtitle: "Scheduled jobs, workflows, reports & safe file organizer" },
    settings: { title: "Settings", subtitle: "Theme, notifications, voice & safe AI configuration" },
  };

  const LIFE_SUBVIEWS = new Set(["tasks", "calendar", "reminders", "notes", "expenses"]);

  const state = {
    activeView: "home",
    ttsEnabled: true,
    webSearchEnabled: true,
    notificationsEnabled: true,
    theme: "dark",
    startView: "home",
    quickActionType: null,
    activeMemoryCategory: "all",
    activeLifeTab: "tasks",
    activeTaskFilter: "all",
    activeStudyTab: "overview",
    activeCareerTab: "overview",
    activeAutoTab: "jobs",
    activeActivityFilter: "all",
    lastDashboardData: null,
    lastFilePreviewFolder: null,
    currentCareerInterviewId: null,
    studyOverview: null,
    currentLesson: null,
    currentQuiz: null,
    currentInterviewId: null,
    busy: false,
    listening: false,
    micPermission: "unknown",
    messageCount: 0,
    voicePollTimer: null,
  };

  const el = {
    appShell: document.getElementById("appShell"),
    sidebarBackdrop: document.getElementById("sidebarBackdrop"),
    collapseBtn: document.getElementById("collapseBtn"),
    menuBtn: document.getElementById("menuBtn"),
    brandName: document.getElementById("brandName"),
    topbarTitle: document.getElementById("topbarTitle"),
    topbarSubtitle: document.getElementById("topbarSubtitle"),

    aiDot: document.getElementById("aiDot"),
    micDot: document.getElementById("micDot"),
    ttsDot: document.getElementById("ttsDot"),
    webDot: document.getElementById("webDot"),
    aiStatusVal: document.getElementById("aiStatusVal"),
    micStatusVal: document.getElementById("micStatusVal"),
    ttsStatusVal: document.getElementById("ttsStatusVal"),
    webStatusVal: document.getElementById("webStatusVal"),
    modelBadge: document.getElementById("modelBadge"),
    topAiChip: document.getElementById("topAiChip"),
    topAiText: document.getElementById("topAiText"),
    topMicChip: document.getElementById("topMicChip"),
    topMicText: document.getElementById("topMicText"),

    ttsToggleBtn: document.getElementById("ttsToggleBtn"),
    resetBtn: document.getElementById("resetBtn"),

    orbStage: document.getElementById("orbStage"),
    orbStatusText: document.getElementById("orbStatusText"),
    orbSubtext: document.getElementById("orbSubtext"),
    starterChips: document.getElementById("starterChips"),
    chatFeed: document.getElementById("chatFeed"),
    toastBanner: document.getElementById("toastBanner"),
    toastText: document.getElementById("toastText"),
    toastClose: document.getElementById("toastClose"),

    chatForm: document.getElementById("chatForm"),
    micBtn: document.getElementById("micBtn"),
    webSearchBtn: document.getElementById("webSearchBtn"),
    messageInput: document.getElementById("messageInput"),
    sendBtn: document.getElementById("sendBtn"),

    setName: document.getElementById("setName"),
    setModel: document.getElementById("setModel"),
    setKeyStatus: document.getElementById("setKeyStatus"),
    setTemp: document.getElementById("setTemp"),
    setTokens: document.getElementById("setTokens"),
    setHistory: document.getElementById("setHistory"),
    setTurns: document.getElementById("setTurns"),
    setTtsEnabled: document.getElementById("setTtsEnabled"),
    setRate: document.getElementById("setRate"),
    setRateValue: document.getElementById("setRateValue"),
    setLang: document.getElementById("setLang"),
    testAudioBtn: document.getElementById("testAudioBtn"),
    clearChatSettingsBtn: document.getElementById("clearChatSettingsBtn"),
    audioCheckMsg: document.getElementById("audioCheckMsg"),

    navMemoryCount: document.getElementById("navMemoryCount"),
    memoryTotalPill: document.getElementById("memoryTotalPill"),
    refreshMemoriesBtn: document.getElementById("refreshMemoriesBtn"),
    memoryAddForm: document.getElementById("memoryAddForm"),
    memoryContentInput: document.getElementById("memoryContentInput"),
    memoryCategoryInput: document.getElementById("memoryCategoryInput"),
    memoryFeedback: document.getElementById("memoryFeedback"),
    memoryFilters: document.getElementById("memoryFilters"),
    memoryList: document.getElementById("memoryList"),

    navTaskCount: document.getElementById("navTaskCount"),
    lifeTabs: document.getElementById("lifeTabs"),
    lifeFeedback: document.getElementById("lifeFeedback"),
    taskForm: document.getElementById("taskForm"),
    taskTitle: document.getElementById("taskTitle"),
    taskPriority: document.getElementById("taskPriority"),
    taskDueDate: document.getElementById("taskDueDate"),
    taskFilters: document.getElementById("taskFilters"),
    taskList: document.getElementById("taskList"),
    scheduleForm: document.getElementById("scheduleForm"),
    schedTitle: document.getElementById("schedTitle"),
    schedDate: document.getElementById("schedDate"),
    schedStart: document.getElementById("schedStart"),
    scheduleList: document.getElementById("scheduleList"),
    reminderForm: document.getElementById("reminderForm"),
    remMessage: document.getElementById("remMessage"),
    remDueAt: document.getElementById("remDueAt"),
    remRecurrence: document.getElementById("remRecurrence"),
    reminderList: document.getElementById("reminderList"),
    noteForm: document.getElementById("noteForm"),
    noteTitle: document.getElementById("noteTitle"),
    noteCategory: document.getElementById("noteCategory"),
    noteContent: document.getElementById("noteContent"),
    noteSearch: document.getElementById("noteSearch"),
    noteList: document.getElementById("noteList"),
    expenseForm: document.getElementById("expenseForm"),
    expAmount: document.getElementById("expAmount"),
    expCategory: document.getElementById("expCategory"),
    expDesc: document.getElementById("expDesc"),
    expDailyTotal: document.getElementById("expDailyTotal"),
    expMonthlyTotal: document.getElementById("expMonthlyTotal"),
    expenseList: document.getElementById("expenseList"),
    summaryGrid: document.getElementById("summaryGrid"),

    navStudyStreak: document.getElementById("navStudyStreak"),
    studyTabs: document.getElementById("studyTabs"),
    studyFeedback: document.getElementById("studyFeedback"),
    studyKpis: document.getElementById("studyKpis"),
    studySubjectsGrid: document.getElementById("studySubjectsGrid"),
    studyWeeklyChart: document.getElementById("studyWeeklyChart"),
    studyInsights: document.getElementById("studyInsights"),
    studyRecentList: document.getElementById("studyRecentList"),
    lessonForm: document.getElementById("lessonForm"),
    lessonSubject: document.getElementById("lessonSubject"),
    lessonTopic: document.getElementById("lessonTopic"),
    lessonDifficulty: document.getElementById("lessonDifficulty"),
    lessonOutput: document.getElementById("lessonOutput"),
    lessonOutputTitle: document.getElementById("lessonOutputTitle"),
    lessonOutputBody: document.getElementById("lessonOutputBody"),
    markTopicDoneBtn: document.getElementById("markTopicDoneBtn"),
    quizGenForm: document.getElementById("quizGenForm"),
    quizSubject: document.getElementById("quizSubject"),
    quizTopic: document.getElementById("quizTopic"),
    quizDifficulty: document.getElementById("quizDifficulty"),
    quizArea: document.getElementById("quizArea"),
    quizHistoryList: document.getElementById("quizHistoryList"),
    codeLang: document.getElementById("codeLang"),
    codeTopic: document.getElementById("codeTopic"),
    codeDifficulty: document.getElementById("codeDifficulty"),
    genProblemBtn: document.getElementById("genProblemBtn"),
    codeProblemCard: document.getElementById("codeProblemCard"),
    codeProblemBody: document.getElementById("codeProblemBody"),
    codeEditor: document.getElementById("codeEditor"),
    codeFeedbackCard: document.getElementById("codeFeedbackCard"),
    codeFeedbackBody: document.getElementById("codeFeedbackBody"),
    intSubject: document.getElementById("intSubject"),
    intTopic: document.getElementById("intTopic"),
    intCount: document.getElementById("intCount"),
    interviewStartForm: document.getElementById("interviewStartForm"),
    interviewActiveCard: document.getElementById("interviewActiveCard"),
    intProgressBadge: document.getElementById("intProgressBadge"),
    intActiveTitle: document.getElementById("intActiveTitle"),
    intQuestionText: document.getElementById("intQuestionText"),
    intMicBtn: document.getElementById("intMicBtn"),
    intAnswerInput: document.getElementById("intAnswerInput"),
    intSubmitAnswerBtn: document.getElementById("intSubmitAnswerBtn"),
    intFeedbackBody: document.getElementById("intFeedbackBody"),
    interviewHistoryList: document.getElementById("interviewHistoryList"),
    planForm: document.getElementById("planForm"),
    planSubject: document.getElementById("planSubject"),
    planTopic: document.getElementById("planTopic"),
    planDate: document.getElementById("planDate"),
    genRevisionBtn: document.getElementById("genRevisionBtn"),
    studyPlanList: document.getElementById("studyPlanList"),

    navCareerPct: document.getElementById("navCareerPct"),
    careerTabs: document.getElementById("careerTabs"),
    careerFeedback: document.getElementById("careerFeedback"),
    careerKpis: document.getElementById("careerKpis"),
    careerDeadlines: document.getElementById("careerDeadlines"),
    careerResumeMeta: document.getElementById("careerResumeMeta"),
    careerTracksSummary: document.getElementById("careerTracksSummary"),
    careerGoalForm: document.getElementById("careerGoalForm"),
    goalTitle: document.getElementById("goalTitle"),
    goalRole: document.getElementById("goalRole"),
    goalCompanies: document.getElementById("goalCompanies"),
    careerGoalsList: document.getElementById("careerGoalsList"),
    milestoneForm: document.getElementById("milestoneForm"),
    msTrack: document.getElementById("msTrack"),
    msTitle: document.getElementById("msTitle"),
    msDate: document.getElementById("msDate"),
    careerMilestonesList: document.getElementById("careerMilestonesList"),
    resumeRole: document.getElementById("resumeRole"),
    resumeMode: document.getElementById("resumeMode"),
    resumeFile: document.getElementById("resumeFile"),
    uploadResumeBtn: document.getElementById("uploadResumeBtn"),
    resumeText: document.getElementById("resumeText"),
    analyzeResumeBtn: document.getElementById("analyzeResumeBtn"),
    resumeOutputCard: document.getElementById("resumeOutputCard"),
    resumeOutputBody: document.getElementById("resumeOutputBody"),
    jobSearchForm: document.getElementById("jobSearchForm"),
    jobSearchQuery: document.getElementById("jobSearchQuery"),
    jobSearchResults: document.getElementById("jobSearchResults"),
    jobAddForm: document.getElementById("jobAddForm"),
    jobCompany: document.getElementById("jobCompany"),
    jobTitle: document.getElementById("jobTitle"),
    jobStatus: document.getElementById("jobStatus"),
    jobsList: document.getElementById("jobsList"),
    skillForm: document.getElementById("skillForm"),
    skillName: document.getElementById("skillName"),
    skillCategory: document.getElementById("skillCategory"),
    skillProf: document.getElementById("skillProf"),
    skillsList: document.getElementById("skillsList"),
    skillGapForm: document.getElementById("skillGapForm"),
    gapRequired: document.getElementById("gapRequired"),
    gapRole: document.getElementById("gapRole"),
    gapOutputCard: document.getElementById("gapOutputCard"),
    gapOutputBody: document.getElementById("gapOutputBody"),
    cIntStartForm: document.getElementById("cIntStartForm"),
    cIntType: document.getElementById("cIntType"),
    cIntTopic: document.getElementById("cIntTopic"),
    cIntCompany: document.getElementById("cIntCompany"),
    cIntActiveCard: document.getElementById("cIntActiveCard"),
    cIntBadge: document.getElementById("cIntBadge"),
    cIntMeta: document.getElementById("cIntMeta"),
    cIntQuestion: document.getElementById("cIntQuestion"),
    cIntMicBtn: document.getElementById("cIntMicBtn"),
    cIntAnswer: document.getElementById("cIntAnswer"),
    cIntSubmitBtn: document.getElementById("cIntSubmitBtn"),
    cIntFeedback: document.getElementById("cIntFeedback"),
    cIntHistory: document.getElementById("cIntHistory"),
    projectForm: document.getElementById("projectForm"),
    projName: document.getElementById("projName"),
    projTech: document.getElementById("projTech"),
    projGithub: document.getElementById("projGithub"),
    projDesc: document.getElementById("projDesc"),
    projectsList: document.getElementById("projectsList"),
    projOutputCard: document.getElementById("projOutputCard"),
    projOutputBody: document.getElementById("projOutputBody"),

    navAutoCount: document.getElementById("navAutoCount"),
    autoTabs: document.getElementById("autoTabs"),
    autoFeedback: document.getElementById("autoFeedback"),
    autoKpis: document.getElementById("autoKpis"),
    autoCreateForm: document.getElementById("autoCreateForm"),
    autoName: document.getElementById("autoName"),
    autoTrigger: document.getElementById("autoTrigger"),
    autoSchedule: document.getElementById("autoSchedule"),
    autoAction: document.getElementById("autoAction"),
    autoJobsList: document.getElementById("autoJobsList"),
    autoReportCard: document.getElementById("autoReportCard"),
    autoReportTitle: document.getElementById("autoReportTitle"),
    autoReportBody: document.getElementById("autoReportBody"),
    autoFolderInput: document.getElementById("autoFolderInput"),
    autoPreviewFilesBtn: document.getElementById("autoPreviewFilesBtn"),
    autoApplyFilesBtn: document.getElementById("autoApplyFilesBtn"),
    autoFilesCard: document.getElementById("autoFilesCard"),
    autoFilesBody: document.getElementById("autoFilesBody"),
    autoRefreshLogsBtn: document.getElementById("autoRefreshLogsBtn"),
    autoLogsList: document.getElementById("autoLogsList"),

    globalSearchInput: document.getElementById("globalSearchInput"),
    globalSearchResults: document.getElementById("globalSearchResults"),
    themeToggleBtn: document.getElementById("themeToggleBtn"),
    navRemCount: document.getElementById("navRemCount"),

    dashGreeting: document.getElementById("dashGreeting"),
    dashClock: document.getElementById("dashClock"),
    dashFeedback: document.getElementById("dashFeedback"),
    dashQuickDrawer: document.getElementById("dashQuickDrawer"),
    dashQuickTitle: document.getElementById("dashQuickTitle"),
    dashQuickClose: document.getElementById("dashQuickClose"),
    dashQuickForm: document.getElementById("dashQuickForm"),
    dashQuickInput: document.getElementById("dashQuickInput"),
    dashQuickMeta: document.getElementById("dashQuickMeta"),
    dashQuickWhen: document.getElementById("dashQuickWhen"),
    dashKpis: document.getElementById("dashKpis"),
    dashTaskDonut: document.getElementById("dashTaskDonut"),
    dashTaskLegend: document.getElementById("dashTaskLegend"),
    dashStudyChart: document.getElementById("dashStudyChart"),
    dashStudyEmpty: document.getElementById("dashStudyEmpty"),
    dashStudyNote: document.getElementById("dashStudyNote"),
    dashCareerBarLabel: document.getElementById("dashCareerBarLabel"),
    dashCareerBar: document.getElementById("dashCareerBar"),
    dashAutoBarLabel: document.getElementById("dashAutoBarLabel"),
    dashAutoBarOk: document.getElementById("dashAutoBarOk"),
    dashAutoBarErr: document.getElementById("dashAutoBarErr"),
    dashTasksList: document.getElementById("dashTasksList"),
    dashRemindersList: document.getElementById("dashRemindersList"),
    dashAutosList: document.getElementById("dashAutosList"),
    dashActivityTabs: document.getElementById("dashActivityTabs"),
    dashConvsList: document.getElementById("dashConvsList"),

    voiceOrbStage: document.getElementById("voiceOrbStage"),
    voiceStatusText: document.getElementById("voiceStatusText"),
    vPillIdle: document.getElementById("vPillIdle"),
    vPillListening: document.getElementById("vPillListening"),
    vPillThinking: document.getElementById("vPillThinking"),
    vPillSpeaking: document.getElementById("vPillSpeaking"),
    voiceBigMicBtn: document.getElementById("voiceBigMicBtn"),
    voiceViewFeedback: document.getElementById("voiceViewFeedback"),
    voiceTranscript: document.getElementById("voiceTranscript"),
    voiceFallbackForm: document.getElementById("voiceFallbackForm"),
    voiceFallbackInput: document.getElementById("voiceFallbackInput"),

    setTheme: document.getElementById("setTheme"),
    setStartView: document.getElementById("setStartView"),
    setNotifEnabled: document.getElementById("setNotifEnabled"),
    setWebDefault: document.getElementById("setWebDefault"),
  };

  function setDotState(node, mode) {
    node.classList.remove("ok", "warn", "err");
    node.classList.add(mode);
  }

  function setOrbState(mode, statusText) {
    el.orbStage.setAttribute("data-state", mode);
    if (el.voiceOrbStage) el.voiceOrbStage.setAttribute("data-state", mode);
    if (statusText) {
      el.orbStatusText.textContent = statusText;
      if (el.voiceStatusText) el.voiceStatusText.textContent = statusText;
    }
    if (el.vPillIdle) {
      el.vPillIdle.classList.toggle("active", mode === "idle");
      el.vPillListening.classList.toggle("active", mode === "listening");
      el.vPillThinking.classList.toggle("active", mode === "thinking");
      el.vPillSpeaking.classList.toggle("active", mode === "speaking");
    }
    if (el.voiceBigMicBtn) {
      el.voiceBigMicBtn.classList.toggle("listening", mode === "listening");
    }
  }

  function showToast(message) {
    el.toastText.textContent = message;
    el.toastBanner.hidden = false;
    if (el.voiceViewFeedback) {
      el.voiceViewFeedback.textContent = message;
      el.voiceViewFeedback.classList.add("error");
      el.voiceViewFeedback.hidden = false;
    }
  }

  function hideToast() {
    el.toastBanner.hidden = true;
    if (el.voiceViewFeedback) {
      el.voiceViewFeedback.hidden = true;
      el.voiceViewFeedback.textContent = "";
      el.voiceViewFeedback.classList.remove("error");
    }
  }

  function formatTime(date = new Date()) {
    return date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  }

  function switchView(viewId) {
    if (!VIEW_META[viewId]) return;
    state.activeView = viewId;

    document.querySelectorAll(".nav-item").forEach((btn) => {
      const isMatch = btn.dataset.view === viewId;
      btn.classList.toggle("active", isMatch);
      btn.setAttribute("aria-selected", String(isMatch));
    });

    const sectionId = LIFE_SUBVIEWS.has(viewId) ? "view-tasks" : `view-${viewId}`;
    document.querySelectorAll(".view").forEach((section) => {
      section.classList.toggle("active", section.id === sectionId);
    });

    el.topbarTitle.textContent = VIEW_META[viewId].title;
    el.topbarSubtitle.textContent = VIEW_META[viewId].subtitle;
    el.appShell.classList.remove("sidebar-open");
    if (el.globalSearchResults) el.globalSearchResults.hidden = true;

    if (viewId === "home") {
      loadDashboard();
    } else if (viewId === "settings") {
      refreshStatus();
    } else if (viewId === "memory") {
      loadMemories();
    } else if (LIFE_SUBVIEWS.has(viewId)) {
      switchLifeTab(viewId);
    } else if (viewId === "study") {
      loadStudyOverview();
    } else if (viewId === "career") {
      loadCareerOverview();
    } else if (viewId === "automation") {
      loadAutomationOverview();
    }
  }

  function updateTtsToggleUI() {
    el.ttsToggleBtn.classList.toggle("muted", !state.ttsEnabled);
    el.ttsToggleBtn.setAttribute("aria-pressed", String(state.ttsEnabled));
    el.setTtsEnabled.checked = state.ttsEnabled;
  }

  function updateWebSearchUI() {
    el.webSearchBtn.classList.toggle("active", state.webSearchEnabled);
    el.webSearchBtn.setAttribute("aria-pressed", String(state.webSearchEnabled));
    setDotState(el.webDot, state.webSearchEnabled ? "ok" : "warn");
    el.webStatusVal.textContent = state.webSearchEnabled ? "On" : "Off";
  }

  function getBrowserVoiceCapabilities() {
    const micSupported = Boolean(
      window.SpeechRecognition || window.webkitSpeechRecognition
    );
    const ttsSupported =
      "speechSynthesis" in window &&
      typeof window.SpeechSynthesisUtterance === "function";
    return { micSupported, ttsSupported };
  }

  function updateBrowserVoiceStatus() {
    const { micSupported, ttsSupported } = getBrowserVoiceCapabilities();

    // Mic status (browser SpeechRecognition + permission state)
    let micMode = "ok";
    let micLabel = "Browser voice available";
    let micChipLabel = "Browser voice available";
    let micTitle = "Browser voice available (permission requested when you speak).";

    if (!micSupported) {
      micMode = "warn";
      micLabel = "Not supported in this browser";
      micChipLabel = "Mic Not Supported";
      micTitle = "Speech recognition is not supported in this browser. Use Chrome or Edge.";
    } else if (state.micPermission === "denied") {
      micMode = "err";
      micLabel = "Permission denied";
      micChipLabel = "Mic Permission Denied";
      micTitle = "Microphone permission is denied. Allow it in your browser site settings.";
    } else if (state.micPermission === "unavailable") {
      micMode = "err";
      micLabel = "No microphone found";
      micChipLabel = "No Microphone";
      micTitle = "No microphone detected by the browser.";
    } else if (state.listening) {
      micMode = "ok";
      micLabel = "Listening";
      micChipLabel = "Mic Listening";
      micTitle = "Listening via browser speech recognition.";
    } else if (state.micPermission === "granted") {
      micMode = "ok";
      micLabel = "Browser voice available";
      micChipLabel = "Browser voice available";
      micTitle = "Browser voice input is available and microphone permission is granted.";
    }

    setDotState(el.micDot, micMode);
    el.micStatusVal.textContent = micLabel;
    if (el.micDot.parentElement) el.micDot.parentElement.title = micTitle;
    setDotState(el.topMicChip.querySelector(".chip-dot"), micMode);
    el.topMicText.textContent = micChipLabel;
    el.topMicChip.title = micTitle;

    // TTS status (browser speechSynthesis)
    const isSpeaking = ttsSupported && window.speechSynthesis.speaking;
    let ttsMode = "ok";
    let ttsLabel = "Browser voice available";
    let ttsTitle = "Browser text-to-speech (speechSynthesis) is available.";

    if (!ttsSupported) {
      ttsMode = "err";
      ttsLabel = "Not supported in this browser";
      ttsTitle = "Browser speech synthesis is not supported in this browser.";
    } else if (!state.ttsEnabled) {
      ttsMode = "warn";
      ttsLabel = "Muted";
      ttsTitle = "Voice replies are muted.";
    } else if (isSpeaking) {
      ttsMode = "ok";
      ttsLabel = "Speaking";
      ttsTitle = "Speaking reply via browser speech synthesis.";
    }

    setDotState(el.ttsDot, ttsMode);
    el.ttsStatusVal.textContent = ttsLabel;
    if (el.ttsDot.parentElement) el.ttsDot.parentElement.title = ttsTitle;
  }

  function watchMicPermission() {
    if (!navigator.permissions || typeof navigator.permissions.query !== "function") {
      return;
    }
    try {
      navigator.permissions
        .query({ name: "microphone" })
        .then((permStatus) => {
          state.micPermission = permStatus.state || "unknown";
          updateBrowserVoiceStatus();
          permStatus.onchange = () => {
            state.micPermission = permStatus.state || "unknown";
            updateBrowserVoiceStatus();
          };
        })
        .catch(() => {
          /* Browser does not support querying microphone permission. */
        });
    } catch {
      /* Ignore unsupported Permissions API errors. */
    }
  }

  function applyStatus(data) {
    el.brandName.textContent = data.assistant_name || "NEXORA AI";
    state.ttsEnabled = Boolean(data.voice_enabled);
    updateTtsToggleUI();
    updateWebSearchUI();

    // AI status
    const aiMode = data.ai_ready ? "ok" : "warn";
    setDotState(el.aiDot, aiMode);
    el.aiStatusVal.textContent = data.ai_ready ? "Connected" : "Setup";
    setDotState(el.topAiChip.querySelector(".chip-dot"), aiMode);
    el.topAiText.textContent = data.ai_ready ? "API Connected" : "API Setup Needed";
    el.modelBadge.textContent = `Model: ${data.model || "—"}`;

    // Voice status reflects browser APIs & mic permission (not backend hardware)
    updateBrowserVoiceStatus();

    // Settings panel values
    el.setName.textContent = data.assistant_name || "—";
    el.setModel.textContent = data.model || "—";
    el.setKeyStatus.textContent = data.api_key_status || "—";
    el.setTemp.textContent = String(data.temperature ?? "—");
    el.setTokens.textContent = String(data.max_output_tokens ?? "—");
    el.setHistory.textContent = `${data.max_history_turns ?? "—"} turns`;
    el.setTurns.textContent = String(data.turns_used ?? 0);
    el.setRate.value = String(data.voice_rate ?? 175);
    el.setRateValue.textContent = String(data.voice_rate ?? 175);
    if (data.voice_language) {
      el.setLang.value = data.voice_language;
    }
    if (typeof data.memory_count === "number") {
      el.navMemoryCount.textContent = String(data.memory_count);
    }
    if (typeof data.pending_tasks_count === "number") {
      el.navTaskCount.textContent = String(data.pending_tasks_count);
    }
    if (typeof data.active_reminders_count === "number" && el.navRemCount) {
      el.navRemCount.textContent = String(data.active_reminders_count);
    }
    if (typeof data.career_readiness_pct === "number") {
      el.navCareerPct.textContent = `${data.career_readiness_pct}%`;
    }
    if (typeof data.automation_count === "number") {
      el.navAutoCount.textContent = String(data.automation_count);
    }
  }

  async function refreshStatus() {
    try {
      const res = await fetch("/api/status");
      if (!res.ok) throw new Error("Backend unavailable");
      const data = await res.json();
      applyStatus(data);
    } catch {
      setDotState(el.aiDot, "err");
      el.aiStatusVal.textContent = "Offline";
      setDotState(el.topAiChip.querySelector(".chip-dot"), "err");
      el.topAiText.textContent = "Backend Offline";
      updateBrowserVoiceStatus();
    }
  }

  /* Safe Markdown-lite DOM renderer (NO innerHTML with untrusted text) */
  function appendInlineText(parent, line) {
    const tokenRegex = /(\*\*[^*]+\*\*|`[^`]+`)/g;
    let lastIndex = 0;
    let match;
    while ((match = tokenRegex.exec(line)) !== null) {
      if (match.index > lastIndex) {
        parent.appendChild(document.createTextNode(line.slice(lastIndex, match.index)));
      }
      const token = match[0];
      if (token.startsWith("**") && token.endsWith("**")) {
        const strong = document.createElement("strong");
        strong.textContent = token.slice(2, -2);
        parent.appendChild(strong);
      } else if (token.startsWith("`") && token.endsWith("`")) {
        const code = document.createElement("code");
        code.textContent = token.slice(1, -1);
        parent.appendChild(code);
      }
      lastIndex = match.index + token.length;
    }
    if (lastIndex < line.length) {
      parent.appendChild(document.createTextNode(line.slice(lastIndex)));
    }
  }

  function renderFormattedContent(container, text) {
    const segments = text.split(/```/);
    segments.forEach((segment, idx) => {
      if (idx % 2 === 1) {
        const firstNewline = segment.indexOf("\n");
        const codeBody = firstNewline >= 0 ? segment.slice(firstNewline + 1) : segment;
        const pre = document.createElement("pre");
        const code = document.createElement("code");
        code.textContent = codeBody.replace(/\n$/, "");
        pre.appendChild(code);
        container.appendChild(pre);
      } else {
        const lines = segment.split(/\n/);
        let paraLines = [];
        const flush = () => {
          if (!paraLines.length) return;
          const p = document.createElement("p");
          paraLines.forEach((l, i) => {
            if (i > 0) p.appendChild(document.createElement("br"));
            appendInlineText(p, l);
          });
          container.appendChild(p);
          paraLines = [];
        };
        lines.forEach((line) => {
          if (line.trim() === "") flush();
          else paraLines.push(line);
        });
        flush();
      }
    });
  }

  function compactOrbIfNeeded() {
    if (state.messageCount > 0) {
      el.orbStage.classList.add("compact");
    } else {
      el.orbStage.classList.remove("compact");
    }
  }

  function isSafeHttpUrl(url) {
    const cleaned = String(url || "").trim().toLowerCase();
    return cleaned.startsWith("https://") || cleaned.startsWith("http://");
  }

  function addMessage(
    role,
    text,
    { source = "text", sources = [], searchMethod = "none", memoryUsed = false, memoryAction = null } = {}
  ) {
    state.messageCount += 1;
    compactOrbIfNeeded();

    const row = document.createElement("div");
    row.className = `msg-row ${role}`;

    const avatar = document.createElement("div");
    avatar.className = "msg-avatar";
    avatar.textContent = role === "user" ? "U" : "N";

    const bubble = document.createElement("div");
    bubble.className = "msg-bubble";

    const content = document.createElement("div");
    content.className = "msg-content";
    if (role === "assistant") {
      renderFormattedContent(content, text);
    } else {
      const p = document.createElement("p");
      p.textContent = text;
      content.appendChild(p);
    }
    bubble.appendChild(content);

    if (role === "assistant" && Array.isArray(sources) && sources.length > 0) {
      const sourcesWrap = document.createElement("div");
      sourcesWrap.className = "msg-sources";
      const label = document.createElement("span");
      label.className = "sources-label";
      label.textContent = "Sources";
      sourcesWrap.appendChild(label);

      sources.forEach((item) => {
        if (!item || !isSafeHttpUrl(item.url)) return;
        const link = document.createElement("a");
        link.className = "source-chip";
        link.href = item.url;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        link.textContent = item.source || item.title || "Source";
        link.title = item.title || item.url;
        sourcesWrap.appendChild(link);
      });

      if (sourcesWrap.children.length > 1) {
        bubble.appendChild(sourcesWrap);
      }
    }

    const footer = document.createElement("div");
    footer.className = "msg-footer";

    const timeEl = document.createElement("span");
    timeEl.textContent = formatTime();
    footer.appendChild(timeEl);

    if (source === "voice") {
      const badge = document.createElement("span");
      badge.className = "msg-badge";
      badge.textContent = "Voice";
      footer.appendChild(badge);
    } else if (role === "assistant" && Array.isArray(sources) && sources.length > 0) {
      const badge = document.createElement("span");
      badge.className = "msg-badge";
      badge.textContent =
        searchMethod === "google_search_grounding" ? "Google Search" : "Live Web";
      footer.appendChild(badge);
    } else if (role === "assistant" && memoryUsed) {
      const badge = document.createElement("span");
      badge.className = "msg-badge";
      badge.textContent = memoryAction ? `Memory • ${memoryAction}` : "Memory";
      footer.appendChild(badge);
    }

    if (role === "assistant") {
      const replay = document.createElement("button");
      replay.type = "button";
      replay.className = "replay-btn";
      replay.textContent = "Speak";
      replay.title = "Play this reply aloud";
      replay.addEventListener("click", () => speakText(text, { manual: true }));
      footer.appendChild(replay);
    }

    bubble.appendChild(footer);
    if (role === "assistant") {
      row.appendChild(avatar);
      row.appendChild(bubble);
    } else {
      row.appendChild(bubble);
      row.appendChild(avatar);
    }

    el.chatFeed.appendChild(row);
    el.chatFeed.scrollTop = el.chatFeed.scrollHeight;

    // Mirror latest messages into the dedicated Voice Assistant transcript.
    if (el.voiceTranscript) {
      if (state.messageCount === 1) el.voiceTranscript.textContent = "";
      const vRow = document.createElement("div");
      vRow.className = `msg-row ${role}`;
      const vBub = document.createElement("div");
      vBub.className = "msg-bubble";
      const vP = document.createElement("p");
      vP.textContent = text;
      vBub.appendChild(vP);
      vRow.appendChild(vBub);
      el.voiceTranscript.appendChild(vRow);
      el.voiceTranscript.scrollTop = el.voiceTranscript.scrollHeight;
    }
    return row;
  }

  function addTypingIndicator(labelText = "NEXORA AI is thinking…") {
    const row = document.createElement("div");
    row.className = "msg-row assistant";
    const avatar = document.createElement("div");
    avatar.className = "msg-avatar";
    avatar.textContent = "N";
    const bubble = document.createElement("div");
    bubble.className = "msg-bubble typing-bubble";
    const dots = document.createElement("div");
    dots.className = "typing-dots";
    dots.appendChild(document.createElement("span"));
    dots.appendChild(document.createElement("span"));
    dots.appendChild(document.createElement("span"));
    const label = document.createElement("span");
    label.className = "typing-label";
    label.textContent = labelText;
    bubble.appendChild(dots);
    bubble.appendChild(label);
    row.appendChild(avatar);
    row.appendChild(bubble);
    el.chatFeed.appendChild(row);
    el.chatFeed.scrollTop = el.chatFeed.scrollHeight;
    return row;
  }

  function setBusy(isBusy) {
    state.busy = isBusy;
    el.sendBtn.disabled = isBusy;
    el.micBtn.disabled = isBusy;
    if (el.voiceBigMicBtn) el.voiceBigMicBtn.disabled = isBusy;
    el.webSearchBtn.disabled = isBusy;
  }

  function pollVoiceStateUntilIdle() {
    if (state.voicePollTimer) clearInterval(state.voicePollTimer);
    state.voicePollTimer = setInterval(async () => {
      try {
        const res = await fetch("/api/voice/state");
        if (!res.ok) return;
        const data = await res.json();
        if (data.state === "speaking") {
          setOrbState("speaking", data.detail || "Speaking reply...");
        } else if (!state.busy && !state.listening) {
          setOrbState("idle", "Ready to assist");
          clearInterval(state.voicePollTimer);
          state.voicePollTimer = null;
        }
      } catch {
        clearInterval(state.voicePollTimer);
        state.voicePollTimer = null;
      }
    }, 350);
  }

  async function speakText(text, { manual = false } = {}) {
    if (!text || !text.trim()) return;
    if (!state.ttsEnabled) {
      if (manual) {
        showToast("Voice replies are muted. Click the speaker icon in the top bar to unmute.");
      }
      return;
    }

    if (!("speechSynthesis" in window)) {
      showToast("Your browser does not support voice replies.");
      return;
    }

    window.speechSynthesis.cancel();

    const utterance = new SpeechSynthesisUtterance(text.trim());
    utterance.lang = el.setLang?.value || "en-IN";

    const speed = Number(el.setRate?.value || 175);
    utterance.rate = Math.max(0.5, Math.min(2, speed / 175));

    utterance.onstart = () => {
      setOrbState("speaking", "Speaking reply...");
      updateBrowserVoiceStatus();
    };

    utterance.onend = () => {
      if (!state.busy && !state.listening) {
        setOrbState("idle", "Ready to assist");
      }
      updateBrowserVoiceStatus();
    };

    utterance.onerror = (event) => {
      if (!state.busy && !state.listening) {
        setOrbState("idle", "Ready to assist");
      }
      updateBrowserVoiceStatus();
      if (event && (event.error === "canceled" || event.error === "interrupted")) {
        return;
      }
      showToast("Could not play the voice reply.");
    };

    window.speechSynthesis.speak(utterance);
  }

  let activeRecognitionStop = null;
  let activeVoiceTarget = null;

  function listenInBrowser({
    onTranscript = null,
    silenceTimeoutMs = 1800,
  } = {}) {
    return new Promise((resolve, reject) => {
      const SpeechRecognition =
        window.SpeechRecognition || window.webkitSpeechRecognition;

      if (!SpeechRecognition) {
        reject(new Error("Speech recognition is not supported. Please use Chrome or Edge."));
        return;
      }

      const recognition = new SpeechRecognition();
      const finalByIndex = [];
      let finalTranscript = "";
      let interimTranscript = "";
      let settled = false;
      let stoppedByUser = false;
      let silenceTimer = null;
      let stopFallbackTimer = null;

      const clearTimers = () => {
        if (silenceTimer) {
          clearTimeout(silenceTimer);
          silenceTimer = null;
        }
        if (stopFallbackTimer) {
          clearTimeout(stopFallbackTimer);
          stopFallbackTimer = null;
        }
      };

      const getFullTranscript = () =>
        [finalTranscript, interimTranscript]
          .filter(Boolean)
          .join(" ")
          .replace(/\s+/g, " ")
          .trim();

      const finish = (fn, value) => {
        if (settled) return;
        settled = true;
        clearTimers();
        if (activeRecognitionStop === stopListening) {
          activeRecognitionStop = null;
        }
        fn(value);
      };

      const finalizeFromBuffer = () => {
        const transcript = getFullTranscript();
        if (transcript) {
          finish(resolve, transcript);
        } else {
          finish(reject, new Error("No speech detected. Please try again."));
        }
      };

      const stopListening = () => {
        if (settled) return;
        stoppedByUser = true;
        clearTimers();
        try {
          recognition.stop();
        } catch {
          finalizeFromBuffer();
          return;
        }
        // Fallback in case the browser delays or skips onend after stop().
        stopFallbackTimer = setTimeout(finalizeFromBuffer, 1200);
      };

      const scheduleSilenceStop = () => {
        if (silenceTimer) clearTimeout(silenceTimer);
        if (!silenceTimeoutMs || silenceTimeoutMs <= 0) return;
        silenceTimer = setTimeout(() => {
          stopListening();
        }, silenceTimeoutMs);
      };

      activeRecognitionStop = stopListening;

      recognition.lang = el.setLang?.value || "en-IN";
      recognition.interimResults = true;
      recognition.maxAlternatives = 1;
      recognition.continuous = true;

      recognition.onresult = (event) => {
        state.micPermission = "granted";
        updateBrowserVoiceStatus();

        let currentInterim = "";
        for (let i = 0; i < event.results.length; i += 1) {
          const result = event.results[i];
          const chunk = (result?.[0]?.transcript || "").trim();
          if (!chunk) continue;
          if (result.isFinal) {
            // Store finalized phrases by index so re-emitted results never overwrite or duplicate.
            finalByIndex[i] = chunk;
          } else {
            currentInterim = currentInterim ? `${currentInterim} ${chunk}` : chunk;
          }
        }

        finalTranscript = finalByIndex.filter(Boolean).join(" ").trim();
        interimTranscript = currentInterim.trim();

        const combined = getFullTranscript();
        if (combined && typeof onTranscript === "function") {
          onTranscript(combined, {
            finalTranscript,
            interimTranscript,
          });
        }

        // Wait for natural pauses between words instead of resolving on the first onresult.
        if (combined) {
          scheduleSilenceStop();
        }
      };

      recognition.onerror = (event) => {
        const errorCode = event?.error;
        if (errorCode === "not-allowed" || errorCode === "service-not-allowed") {
          state.micPermission = "denied";
          updateBrowserVoiceStatus();
        } else if (errorCode === "audio-capture") {
          state.micPermission = "unavailable";
          updateBrowserVoiceStatus();
        }

        // Preserve already-captured words if a pause triggers no-speech or user stops early.
        const captured = getFullTranscript();
        if (captured && (errorCode === "no-speech" || (errorCode === "aborted" && stoppedByUser))) {
          finish(resolve, captured);
          return;
        }

        const messages = {
          "not-allowed": "Allow microphone permission in your browser.",
          "service-not-allowed": "Allow microphone permission in your browser.",
          "no-speech": "No speech detected. Please try again.",
          "audio-capture": "No microphone detected.",
          "network": "Speech recognition network error. Check your internet.",
          "aborted": "Voice input was cancelled.",
        };
        finish(reject, new Error(messages[errorCode] || "Voice input failed."));
      };

      recognition.onend = () => {
        finalizeFromBuffer();
      };

      try {
        recognition.start();
      } catch (error) {
        finish(reject, error);
      }
    });
  }

  async function sendMessage(rawText, { source = "text", speakReply = false } = {}) {
    const text = rawText.trim();
    if (!text || state.busy) return;

    hideToast();
    addMessage("user", text, { source });
    el.messageInput.value = "";
    autoResizeInput();

    setBusy(true);
    const useWeb = state.webSearchEnabled;
    setOrbState("thinking", useWeb ? "Searching web…" : "Thinking…");
    const typingRow = addTypingIndicator(
      useWeb ? "Searching web & thinking…" : "NEXORA AI is thinking…"
    );

    try {
      const res = await fetch("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          message: text,
          speak: false,
          use_web_search: useWeb,
        }),
      });
      typingRow.remove();

      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        const detail = data.detail || "Could not get a reply from Gemini.";
        showToast(detail);
        setOrbState("error", "AI connection error");
        setTimeout(() => {
          if (!state.busy && !state.listening) setOrbState("idle", "Ready to assist");
        }, 2500);
        return;
      }

      if (data.search_notice) {
        showToast(data.search_notice);
      }

      addMessage("assistant", data.reply, {
        source: speakReply ? "voice" : "text",
        sources: data.sources || [],
        searchMethod: data.search_method || "none",
        memoryUsed: Boolean(data.memory_used),
        memoryAction: data.memory_action || null,
      });
      el.setTurns.textContent = String(data.turns_used ?? 0);
      if (typeof data.memory_count === "number") {
        el.navMemoryCount.textContent = String(data.memory_count);
      }

      if (speakReply && state.ttsEnabled) {
        speakText(data.reply);
      } else {
        setOrbState("idle", "Ready to assist");
      }
    } catch {
      typingRow.remove();
      showToast("Could not reach the local NEXORA AI backend.");
      setOrbState("error", "Backend offline");
    } finally {
      setBusy(false);
    }
  }

  async function triggerVoiceListen() {
    if (state.busy) return;
    if (state.listening) {
      if (activeVoiceTarget === "chat" && activeRecognitionStop) {
        activeRecognitionStop();
      }
      return;
    }

    hideToast();
    state.listening = true;
    activeVoiceTarget = "chat";
    el.micBtn.classList.add("listening");
    el.micBtn.title = "Listening… click again to stop and send";
    if (el.voiceBigMicBtn) {
      el.voiceBigMicBtn.classList.add("listening");
      el.voiceBigMicBtn.title = "Listening… click again to stop and send";
    }
    el.sendBtn.disabled = true;
    setOrbState("listening", "Listening… speak now (click mic to stop)");
    updateBrowserVoiceStatus();

    try {
      const transcript = await listenInBrowser({
        onTranscript: (liveText) => {
          setOrbState("listening", `Listening: "${liveText}"`);
        },
      });
      state.listening = false;
      activeVoiceTarget = null;
      el.micBtn.classList.remove("listening");
      el.micBtn.title = "Click to speak (uses your microphone)";
      if (el.voiceBigMicBtn) {
        el.voiceBigMicBtn.classList.remove("listening");
        el.voiceBigMicBtn.title = "Speak to NEXORA AI";
      }
      updateBrowserVoiceStatus();
      if (transcript) {
        await sendMessage(transcript, { source: "voice", speakReply: state.ttsEnabled });
      }
    } catch (error) {
      const msg = error?.message || "Voice input failed. You can type your message instead.";
      showToast(msg);
      const isSoftError = msg.toLowerCase().includes("no speech") || msg.toLowerCase().includes("cancelled");
      setOrbState(isSoftError ? "idle" : "error", isSoftError ? "Ready to assist" : "Voice unavailable");
      if (state.activeView === "chat") {
        el.messageInput.focus();
      } else if (el.voiceFallbackInput && state.activeView === "voice") {
        el.voiceFallbackInput.focus();
      }
    } finally {
      state.listening = false;
      if (activeVoiceTarget === "chat") activeVoiceTarget = null;
      el.micBtn.classList.remove("listening");
      el.micBtn.title = "Click to speak (uses your microphone)";
      if (el.voiceBigMicBtn) {
        el.voiceBigMicBtn.classList.remove("listening");
        el.voiceBigMicBtn.title = "Speak to NEXORA AI";
      }
      updateBrowserVoiceStatus();
      if (!state.busy) {
        el.micBtn.disabled = false;
        if (el.voiceBigMicBtn) el.voiceBigMicBtn.disabled = false;
        el.sendBtn.disabled = false;
      }
    }
  }

  async function resetConversation() {
    try {
      if ("speechSynthesis" in window) window.speechSynthesis.cancel();
      updateBrowserVoiceStatus();
      await fetch("/api/reset", { method: "POST" });
      el.chatFeed.textContent = "";
      if (el.voiceTranscript) {
        el.voiceTranscript.textContent = "";
        const empty = document.createElement("div");
        empty.className = "memory-empty";
        empty.textContent = "Your voice conversation transcript will appear here.";
        el.voiceTranscript.appendChild(empty);
      }
      state.messageCount = 0;
      compactOrbIfNeeded();
      hideToast();
      setOrbState("idle", "Ready to assist");
      el.setTurns.textContent = "0";
      if (state.activeView !== "chat") switchView("chat");
      el.messageInput.focus();
    } catch {
      showToast("Could not reset conversation right now.");
    }
  }

  async function updateVoiceSettings(patch) {
    if (typeof patch.voice_enabled === "boolean") {
      state.ttsEnabled = patch.voice_enabled;
      if (!state.ttsEnabled && "speechSynthesis" in window) {
        window.speechSynthesis.cancel();
      }
      updateTtsToggleUI();
      updateBrowserVoiceStatus();
    }
    try {
      const res = await fetch("/api/settings/voice", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(patch),
      });
      if (!res.ok) return;
      const updated = await res.json();
      state.ttsEnabled = Boolean(updated.voice_enabled);
      updateTtsToggleUI();
      updateBrowserVoiceStatus();
      refreshStatus();
    } catch {
      showToast("Failed to update voice setting.");
    }
  }

  function autoResizeInput() {
    el.messageInput.style.height = "auto";
    el.messageInput.style.height = `${Math.min(el.messageInput.scrollHeight, 140)}px`;
  }

  /* ---------- Event Wiring ---------- */
  document.querySelectorAll(".nav-item").forEach((btn) => {
    btn.addEventListener("click", () => switchView(btn.dataset.view));
  });

  document.querySelectorAll("[data-goto]").forEach((btn) => {
    btn.addEventListener("click", () => switchView(btn.dataset.goto));
  });

  el.collapseBtn.addEventListener("click", () => {
    const collapsed = el.appShell.classList.toggle("sidebar-collapsed");
    el.collapseBtn.setAttribute("aria-expanded", String(!collapsed));
    el.collapseBtn.title = collapsed ? "Expand sidebar" : "Collapse sidebar";
    try {
      localStorage.setItem("manii_sidebar_collapsed", collapsed ? "1" : "0");
    } catch {
      /* ignore storage errors */
    }
  });

  el.webSearchBtn.addEventListener("click", () => {
    state.webSearchEnabled = !state.webSearchEnabled;
    updateWebSearchUI();
    try {
      localStorage.setItem("manii_web_search_v2", state.webSearchEnabled ? "1" : "0");
    } catch {
      /* ignore storage errors */
    }
  });

  el.menuBtn.addEventListener("click", () => {
    el.appShell.classList.toggle("sidebar-open");
  });
  el.sidebarBackdrop.addEventListener("click", () => {
    el.appShell.classList.remove("sidebar-open");
  });

  el.starterChips.addEventListener("click", (event) => {
    const btn = event.target.closest("[data-prompt]");
    if (!btn) return;
    sendMessage(btn.dataset.prompt, { source: "text", speakReply: state.ttsEnabled });
  });

  el.chatForm.addEventListener("submit", (event) => {
    event.preventDefault();
    sendMessage(el.messageInput.value, { source: "text", speakReply: false });
  });

  el.messageInput.addEventListener("input", autoResizeInput);
  el.messageInput.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      sendMessage(el.messageInput.value, { source: "text", speakReply: false });
    }
  });

  el.micBtn.addEventListener("click", triggerVoiceListen);
  el.resetBtn.addEventListener("click", resetConversation);
  el.clearChatSettingsBtn.addEventListener("click", resetConversation);
  el.toastClose.addEventListener("click", hideToast);

  el.ttsToggleBtn.addEventListener("click", () => {
    updateVoiceSettings({ voice_enabled: !state.ttsEnabled });
  });

  el.setTtsEnabled.addEventListener("change", () => {
    updateVoiceSettings({ voice_enabled: el.setTtsEnabled.checked });
  });

  el.setRate.addEventListener("input", () => {
    el.setRateValue.textContent = el.setRate.value;
  });
  el.setRate.addEventListener("change", () => {
    updateVoiceSettings({ voice_rate: Number(el.setRate.value) });
  });

  el.setLang.addEventListener("change", () => {
    updateVoiceSettings({ voice_language: el.setLang.value });
  });

  el.testAudioBtn.addEventListener("click", () => {
    const micSupported = Boolean(
      window.SpeechRecognition || window.webkitSpeechRecognition
    );
    const ttsSupported = "speechSynthesis" in window;
    const lang = el.setLang?.value || "en-IN";
    el.audioCheckMsg.textContent =
      `Browser Mic: ${micSupported ? "Supported" : "Unsupported (use Chrome/Edge)"} • ` +
      `Browser Speaker: ${ttsSupported ? (state.ttsEnabled ? "Supported" : "Muted") : "Unsupported"} (${lang})`;
    if (ttsSupported && state.ttsEnabled) {
      speakText("NEXORA AI browser voice check is working.");
    }
    refreshStatus();
  });

  document.addEventListener("keydown", (event) => {
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
      event.preventDefault();
      switchView("chat");
      el.messageInput.focus();
    }
  });

  /* ---------- Phase 3: Memory UI ---------- */
  function showMemoryFeedback(text, isError = false) {
    el.memoryFeedback.textContent = text;
    el.memoryFeedback.classList.toggle("error", isError);
    el.memoryFeedback.hidden = false;
  }

  function renderMemories(memories) {
    el.memoryList.textContent = "";
    el.memoryTotalPill.textContent = `${memories.length} Saved`;

    if (!memories.length) {
      const empty = document.createElement("div");
      empty.className = "memory-empty";
      empty.textContent =
        "No saved memories in this view yet. Add one above, or say/type 'Remember that...' in Chat.";
      el.memoryList.appendChild(empty);
      return;
    }

    memories.forEach((item) => {
      const card = document.createElement("div");
      card.className = "memory-card";

      const top = document.createElement("div");
      top.className = "memory-card-top";
      const badge = document.createElement("span");
      badge.className = "memory-cat-badge";
      badge.textContent = item.category;
      const idEl = document.createElement("span");
      idEl.className = "memory-id";
      idEl.textContent = `#${item.id}`;
      const dateEl = document.createElement("span");
      dateEl.className = "memory-date";
      dateEl.textContent = `Updated ${item.updated_at}`;
      top.append(badge, idEl, dateEl);

      const contentEl = document.createElement("p");
      contentEl.className = "memory-text";
      contentEl.textContent = item.memory_content;

      const actions = document.createElement("div");
      actions.className = "memory-actions";

      const editBtn = document.createElement("button");
      editBtn.type = "button";
      editBtn.className = "secondary-btn";
      editBtn.textContent = "Edit";
      editBtn.addEventListener("click", async () => {
        const nextText = window.prompt("Update this memory:", item.memory_content);
        if (nextText === null || !nextText.trim()) return;
        try {
          const res = await fetch(`/api/memories/${item.id}`, {
            method: "PUT",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ memory_content: nextText.trim(), category: item.category }),
          });
          const data = await res.json().catch(() => ({}));
          if (!res.ok) {
            showMemoryFeedback(data.detail || "Could not update memory.", true);
            return;
          }
          showMemoryFeedback(`Updated memory #${item.id}.`);
          loadMemories();
          refreshStatus();
        } catch {
          showMemoryFeedback("Backend unreachable while updating memory.", true);
        }
      });

      const delBtn = document.createElement("button");
      delBtn.type = "button";
      delBtn.className = "danger-btn";
      delBtn.textContent = "Delete";
      delBtn.addEventListener("click", async () => {
        const ok = window.confirm(
          `Delete memory #${item.id} (${item.category})?\n\n"${item.memory_content}"`
        );
        if (!ok) return;
        try {
          const res = await fetch(`/api/memories/${item.id}?confirmed=true`, {
            method: "DELETE",
          });
          const data = await res.json().catch(() => ({}));
          if (!res.ok) {
            showMemoryFeedback(data.detail || "Could not delete memory.", true);
            return;
          }
          showMemoryFeedback(`Deleted memory #${item.id}.`);
          loadMemories();
          refreshStatus();
        } catch {
          showMemoryFeedback("Backend unreachable while deleting memory.", true);
        }
      });

      actions.append(editBtn, delBtn);
      card.append(top, contentEl, actions);
      el.memoryList.appendChild(card);
    });
  }

  async function loadMemories() {
    const query =
      state.activeMemoryCategory && state.activeMemoryCategory !== "all"
        ? `?category=${encodeURIComponent(state.activeMemoryCategory)}`
        : "";
    try {
      const res = await fetch(`/api/memories${query}`);
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        showMemoryFeedback(data.detail || "Failed to load memories.", true);
        return;
      }
      renderMemories(data.memories || []);
      if (state.activeMemoryCategory === "all") {
        el.navMemoryCount.textContent = String(data.count ?? 0);
      }
    } catch {
      showMemoryFeedback("Could not reach the local memory API.", true);
    }
  }

  el.refreshMemoriesBtn.addEventListener("click", () => {
    el.memoryFeedback.hidden = true;
    loadMemories();
  });

  el.memoryAddForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const content = el.memoryContentInput.value.trim();
    if (!content) return;
    const category = el.memoryCategoryInput.value || null;
    try {
      const res = await fetch("/api/memories", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ memory_content: content, category }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        showMemoryFeedback(data.detail || "Could not save memory.", true);
        return;
      }
      el.memoryContentInput.value = "";
      if (data.status === "already_exists") {
        showMemoryFeedback(`Already saved under ${data.memory.category} (#${data.memory.id}).`);
      } else {
        showMemoryFeedback(`Saved under ${data.memory.category} (#${data.memory.id}).`);
      }
      loadMemories();
      refreshStatus();
    } catch {
      showMemoryFeedback("Could not reach the local memory API.", true);
    }
  });

  el.memoryFilters.addEventListener("click", (event) => {
    const pill = event.target.closest("[data-category]");
    if (!pill) return;
    state.activeMemoryCategory = pill.dataset.category;
    el.memoryFilters.querySelectorAll(".filter-pill").forEach((b) => {
      b.classList.toggle("active", b === pill);
    });
    loadMemories();
  });

  /* ---------- Phase 5: Daily Life Manager UI ---------- */
  function showLifeFeedback(text, isError = false) {
    el.lifeFeedback.textContent = text;
    el.lifeFeedback.classList.toggle("error", isError);
    el.lifeFeedback.hidden = false;
  }

  function switchLifeTab(tabName) {
    state.activeLifeTab = tabName;
    el.lifeTabs.querySelectorAll("[data-life-tab]").forEach((b) => {
      b.classList.toggle("active", b.dataset.lifeTab === tabName);
    });
    document.querySelectorAll("#view-tasks .life-panel").forEach((p) => {
      p.classList.toggle("active", p.id === `life-${tabName}`);
    });
    loadActiveLifeTab();
  }

  function loadActiveLifeTab() {
    el.lifeFeedback.hidden = true;
    const todayIso = new Date().toISOString().slice(0, 10);
    if (!el.schedDate.value) el.schedDate.value = todayIso;
    if (state.activeLifeTab === "tasks") loadTasks();
    else if (state.activeLifeTab === "calendar") loadSchedules();
    else if (state.activeLifeTab === "reminders") loadReminders();
    else if (state.activeLifeTab === "notes") loadNotes();
    else if (state.activeLifeTab === "expenses") loadExpenses();
    else if (state.activeLifeTab === "summary") loadDailySummary();
  }

  function makeEmptyEl(msg) {
    const div = document.createElement("div");
    div.className = "memory-empty";
    div.textContent = msg;
    return div;
  }

  async function confirmDeleteApi(url, label, reloadFn) {
    if (!window.confirm(`Delete ${label}?`)) return;
    const res = await fetch(`${url}?confirmed=true`, { method: "DELETE" });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      showLifeFeedback(err.detail || "Delete failed.", true);
      return;
    }
    showLifeFeedback(`Deleted ${label}.`);
    reloadFn();
    refreshStatus();
  }

  async function loadTasks() {
    const res = await fetch(`/api/tasks?status=${state.activeTaskFilter}`);
    const data = await res.json().catch(() => ({ tasks: [] }));
    el.taskList.textContent = "";
    const tasks = data.tasks || [];
    if (!tasks.length) {
      el.taskList.appendChild(makeEmptyEl("No tasks here yet. Add one above or say 'Add a task to study Python'."));
      return;
    }
    tasks.forEach((t) => {
      const card = document.createElement("div");
      card.className = `memory-card${t.completed ? " task-done" : ""}`;
      const top = document.createElement("div");
      top.className = "memory-card-top";
      const badge = document.createElement("span");
      badge.className = `memory-cat-badge prio-${t.priority}`;
      badge.textContent = t.priority.toUpperCase();
      const idEl = document.createElement("span");
      idEl.className = "memory-id";
      idEl.textContent = `#${t.id}`;
      const dueEl = document.createElement("span");
      dueEl.className = "memory-date";
      dueEl.textContent = t.due_date ? `Due ${t.due_date}` : (t.completed ? "Completed" : "No due date");
      top.append(badge, idEl, dueEl);
      const text = document.createElement("p");
      text.className = "memory-text";
      text.textContent = t.title;
      const actions = document.createElement("div");
      actions.className = "memory-actions";
      const toggleBtn = document.createElement("button");
      toggleBtn.className = "secondary-btn";
      toggleBtn.type = "button";
      toggleBtn.textContent = t.completed ? "Reopen" : "Complete";
      toggleBtn.addEventListener("click", async () => {
        await fetch(`/api/tasks/${t.id}`, {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ title: t.title, priority: t.priority, due_date: t.due_date, completed: !t.completed }),
        });
        loadTasks();
        refreshStatus();
      });
      const delBtn = document.createElement("button");
      delBtn.className = "danger-btn";
      delBtn.type = "button";
      delBtn.textContent = "Delete";
      delBtn.addEventListener("click", () => confirmDeleteApi(`/api/tasks/${t.id}`, `task #${t.id}`, loadTasks));
      actions.append(toggleBtn, delBtn);
      card.append(top, text, actions);
      el.taskList.appendChild(card);
    });
  }

  async function loadSchedules() {
    const res = await fetch("/api/schedules");
    const data = await res.json().catch(() => ({ schedules: [] }));
    el.scheduleList.textContent = "";
    const items = data.schedules || [];
    if (!items.length) {
      el.scheduleList.appendChild(makeEmptyEl("No scheduled activities yet."));
      return;
    }
    items.forEach((s) => {
      const card = document.createElement("div");
      card.className = "memory-card";
      const top = document.createElement("div");
      top.className = "memory-card-top";
      const badge = document.createElement("span");
      badge.className = "memory-cat-badge";
      badge.textContent = `${s.schedule_date} • ${s.start_time}`;
      const idEl = document.createElement("span");
      idEl.className = "memory-id";
      idEl.textContent = `#${s.id}`;
      top.append(badge, idEl);
      const text = document.createElement("p");
      text.className = "memory-text";
      text.textContent = s.title;
      const actions = document.createElement("div");
      actions.className = "memory-actions";
      const delBtn = document.createElement("button");
      delBtn.className = "danger-btn";
      delBtn.type = "button";
      delBtn.textContent = "Delete";
      delBtn.addEventListener("click", () => confirmDeleteApi(`/api/schedules/${s.id}`, `schedule #${s.id}`, loadSchedules));
      actions.appendChild(delBtn);
      card.append(top, text, actions);
      el.scheduleList.appendChild(card);
    });
  }

  async function loadReminders() {
    const res = await fetch("/api/reminders");
    const data = await res.json().catch(() => ({ reminders: [] }));
    el.reminderList.textContent = "";
    const items = data.reminders || [];
    if (!items.length) {
      el.reminderList.appendChild(makeEmptyEl("No reminders yet. Try saying 'Remind me to study tomorrow'."));
      return;
    }
    items.forEach((r) => {
      const card = document.createElement("div");
      card.className = `memory-card${r.active ? "" : " task-done"}`;
      const top = document.createElement("div");
      top.className = "memory-card-top";
      const badge = document.createElement("span");
      badge.className = "memory-cat-badge";
      badge.textContent = r.recurrence === "none" ? r.due_at : `${r.due_at} (${r.recurrence})`;
      const statusEl = document.createElement("span");
      statusEl.className = "memory-date";
      statusEl.textContent = r.active ? "Active" : "Triggered";
      top.append(badge, statusEl);
      const text = document.createElement("p");
      text.className = "memory-text";
      text.textContent = r.message;
      const actions = document.createElement("div");
      actions.className = "memory-actions";
      const delBtn = document.createElement("button");
      delBtn.className = "danger-btn";
      delBtn.type = "button";
      delBtn.textContent = "Delete";
      delBtn.addEventListener("click", () => confirmDeleteApi(`/api/reminders/${r.id}`, `reminder #${r.id}`, loadReminders));
      actions.appendChild(delBtn);
      card.append(top, text, actions);
      el.reminderList.appendChild(card);
    });
  }

  async function loadNotes() {
    const q = el.noteSearch.value.trim();
    const res = await fetch(`/api/notes${q ? `?q=${encodeURIComponent(q)}` : ""}`);
    const data = await res.json().catch(() => ({ notes: [] }));
    el.noteList.textContent = "";
    const items = data.notes || [];
    if (!items.length) {
      el.noteList.appendChild(makeEmptyEl("No notes found."));
      return;
    }
    items.forEach((n) => {
      const card = document.createElement("div");
      card.className = "memory-card";
      const top = document.createElement("div");
      top.className = "memory-card-top";
      const badge = document.createElement("span");
      badge.className = "memory-cat-badge";
      badge.textContent = n.category;
      const titleEl = document.createElement("strong");
      titleEl.textContent = n.title;
      const dateEl = document.createElement("span");
      dateEl.className = "memory-date";
      dateEl.textContent = n.updated_at;
      top.append(badge, titleEl, dateEl);
      const text = document.createElement("p");
      text.className = "memory-text";
      text.textContent = n.content;
      const actions = document.createElement("div");
      actions.className = "memory-actions";
      const delBtn = document.createElement("button");
      delBtn.className = "danger-btn";
      delBtn.type = "button";
      delBtn.textContent = "Delete";
      delBtn.addEventListener("click", () => confirmDeleteApi(`/api/notes/${n.id}`, `note #${n.id}`, loadNotes));
      actions.appendChild(delBtn);
      card.append(top, text, actions);
      el.noteList.appendChild(card);
    });
  }

  async function loadExpenses() {
    const res = await fetch("/api/expenses");
    const data = await res.json().catch(() => ({ expenses: [], totals: { daily_total: 0, monthly_total: 0 } }));
    el.expDailyTotal.textContent = `₹${Number(data.totals?.daily_total || 0).toFixed(2)}`;
    el.expMonthlyTotal.textContent = `₹${Number(data.totals?.monthly_total || 0).toFixed(2)}`;
    el.expenseList.textContent = "";
    const items = data.expenses || [];
    if (!items.length) {
      el.expenseList.appendChild(makeEmptyEl("No expenses logged yet."));
      return;
    }
    items.forEach((e) => {
      const card = document.createElement("div");
      card.className = "memory-card";
      const top = document.createElement("div");
      top.className = "memory-card-top";
      const badge = document.createElement("span");
      badge.className = "memory-cat-badge";
      badge.textContent = e.category;
      const amtEl = document.createElement("strong");
      amtEl.textContent = `₹${Number(e.amount).toFixed(2)}`;
      const dateEl = document.createElement("span");
      dateEl.className = "memory-date";
      dateEl.textContent = e.expense_date;
      top.append(badge, amtEl, dateEl);
      const text = document.createElement("p");
      text.className = "memory-text";
      text.textContent = e.description || e.category;
      const actions = document.createElement("div");
      actions.className = "memory-actions";
      const delBtn = document.createElement("button");
      delBtn.className = "danger-btn";
      delBtn.type = "button";
      delBtn.textContent = "Delete";
      delBtn.addEventListener("click", () => confirmDeleteApi(`/api/expenses/${e.id}`, `expense #${e.id}`, loadExpenses));
      actions.appendChild(delBtn);
      card.append(top, text, actions);
      el.expenseList.appendChild(card);
    });
  }

  async function loadDailySummary() {
    const res = await fetch("/api/summary");
    const s = await res.json().catch(() => null);
    el.summaryGrid.textContent = "";
    if (!s) return;
    const sections = [
      ["Completed Today", (s.completed_today || []).map((t) => t.title)],
      ["Pending Tasks", (s.pending_tasks || []).map((t) => `[${t.priority}] ${t.title}`)],
      ["Today's Schedule", (s.today_schedule || []).map((i) => `${i.start_time} — ${i.title}`)],
      ["Upcoming Reminders", (s.upcoming_reminders || []).map((r) => `${r.due_at} — ${r.message}`)],
      ["Expenses", [`Today: ₹${Number(s.expenses?.daily_total || 0).toFixed(2)}`, `Month (${s.expenses?.month}): ₹${Number(s.expenses?.monthly_total || 0).toFixed(2)}`]],
      ["Important Notes", (s.important_notes || []).map((n) => `${n.title}: ${n.content}`)],
    ];
    sections.forEach(([title, rows]) => {
      const card = document.createElement("div");
      card.className = "summary-card";
      const h = document.createElement("h4");
      h.textContent = `${title} (${rows.length})`;
      const ul = document.createElement("ul");
      if (!rows.length) {
        const li = document.createElement("li");
        li.textContent = "None";
        ul.appendChild(li);
      } else {
        rows.slice(0, 5).forEach((line) => {
          const li = document.createElement("li");
          li.textContent = line;
          ul.appendChild(li);
        });
      }
      card.append(h, ul);
      el.summaryGrid.appendChild(card);
    });
  }

  el.lifeTabs.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-life-tab]");
    if (btn) switchLifeTab(btn.dataset.lifeTab);
  });

  el.taskFilters.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-task-filter]");
    if (!btn) return;
    state.activeTaskFilter = btn.dataset.taskFilter;
    el.taskFilters.querySelectorAll("[data-task-filter]").forEach((b) => b.classList.toggle("active", b === btn));
    loadTasks();
  });

  el.taskForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const res = await fetch("/api/tasks", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ title: el.taskTitle.value.trim(), priority: el.taskPriority.value, due_date: el.taskDueDate.value || null }),
    });
    if (res.ok) { el.taskTitle.value = ""; loadTasks(); refreshStatus(); }
    else { showLifeFeedback("Could not add task.", true); }
  });

  el.scheduleForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const res = await fetch("/api/schedules", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ title: el.schedTitle.value.trim(), schedule_date: el.schedDate.value, start_time: el.schedStart.value }),
    });
    if (res.ok) { el.schedTitle.value = ""; loadSchedules(); }
    else { showLifeFeedback("Could not save schedule item.", true); }
  });

  el.reminderForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const res = await fetch("/api/reminders", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message: el.remMessage.value.trim(), due_at: el.remDueAt.value.replace("T", " "), recurrence: el.remRecurrence.value }),
    });
    if (res.ok) { el.remMessage.value = ""; loadReminders(); refreshStatus(); }
    else { showLifeFeedback("Could not set reminder.", true); }
  });

  el.noteForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const res = await fetch("/api/notes", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ title: el.noteTitle.value.trim(), content: el.noteContent.value.trim(), category: el.noteCategory.value }),
    });
    if (res.ok) { el.noteTitle.value = ""; el.noteContent.value = ""; loadNotes(); }
    else { showLifeFeedback("Could not save note.", true); }
  });

  el.noteSearch.addEventListener("input", () => loadNotes());

  el.expenseForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const res = await fetch("/api/expenses", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ amount: Number(el.expAmount.value), category: el.expCategory.value, description: el.expDesc.value.trim() }),
    });
    if (res.ok) { el.expAmount.value = ""; el.expDesc.value = ""; loadExpenses(); }
    else { showLifeFeedback("Could not log expense.", true); }
  });

  async function pollDueReminders() {
    if (!state.notificationsEnabled) return;
    try {
      const res = await fetch("/api/reminders/notifications");
      if (!res.ok) return;
      const data = await res.json();
      (data.notifications || []).forEach((n) => {
        showToast(`Reminder due (${n.due_at}): ${n.message}`);
      });
    } catch {
      /* ignore background poll failures */
    }
  }

  /* ---------- Phase 6: Study & Learning Assistant UI ---------- */
  function showStudyFeedback(text, isError = false) {
    el.studyFeedback.textContent = text;
    el.studyFeedback.classList.toggle("error", isError);
    el.studyFeedback.hidden = false;
  }

  function populateSelectOptions(selectEl, items) {
    if (selectEl.options.length > 0) return;
    items.forEach((name) => {
      const opt = document.createElement("option");
      opt.value = name;
      opt.textContent = name;
      selectEl.appendChild(opt);
    });
  }

  function switchStudyTab(tabName) {
    state.activeStudyTab = tabName;
    el.studyTabs.querySelectorAll("[data-study-tab]").forEach((b) => {
      b.classList.toggle("active", b.dataset.studyTab === tabName);
    });
    document.querySelectorAll("#view-study .life-panel").forEach((p) => {
      p.classList.toggle("active", p.id === `study-${tabName}`);
    });
    if (tabName === "overview" || tabName === "quiz" || tabName === "interview" || tabName === "planner") {
      loadStudyOverview();
    }
  }

  async function loadStudyOverview() {
    if (!el.planDate.value) el.planDate.value = new Date().toISOString().slice(0, 10);
    const res = await fetch("/api/study/overview");
    if (!res.ok) return;
    const ov = await res.json();
    state.studyOverview = ov;
    el.navStudyStreak.textContent = `${ov.streak_days || 0}d`;

    const allSubNames = (ov.subjects || []).map((s) => s.name);
    populateSelectOptions(el.lessonSubject, allSubNames);
    populateSelectOptions(el.quizSubject, allSubNames);
    populateSelectOptions(el.planSubject, allSubNames);
    populateSelectOptions(el.intSubject, ov.interview_subjects || allSubNames);

    // KPIs
    el.studyKpis.textContent = "";
    [
      ["Overall Progress", `${ov.overall_progress_pct}%`],
      ["Topics Completed", `${ov.topics_completed}/${ov.total_topics}`],
      ["Avg Quiz Score", `${ov.avg_quiz_pct}%`],
      ["Learning Streak", `${ov.streak_days} day(s)`],
    ].forEach(([lbl, val]) => {
      const card = document.createElement("div");
      card.className = "stat-card";
      const sp = document.createElement("span");
      sp.textContent = lbl;
      const st = document.createElement("strong");
      st.textContent = val;
      card.append(sp, st);
      el.studyKpis.appendChild(card);
    });

    // 9 Subject cards
    el.studySubjectsGrid.textContent = "";
    (ov.subjects || []).forEach((s) => {
      const card = document.createElement("div");
      card.className = "subject-card";
      const top = document.createElement("div");
      top.className = "subject-top";
      const ic = document.createElement("div");
      ic.className = "subject-icon";
      ic.textContent = s.icon;
      const nm = document.createElement("div");
      nm.className = "subject-name";
      nm.textContent = s.name;
      top.append(ic, nm);
      const meta = document.createElement("div");
      meta.className = "subject-meta";
      meta.textContent = `${s.completed_topics}/${s.total_topics} topics` + (s.avg_quiz_pct !== null ? ` • Quiz avg ${s.avg_quiz_pct}%` : "");
      const track = document.createElement("div");
      track.className = "progress-track";
      const fill = document.createElement("div");
      fill.className = "progress-fill";
      fill.style.width = `${s.progress_pct}%`;
      track.appendChild(fill);
      card.append(top, meta, track);
      card.addEventListener("click", () => {
        el.lessonSubject.value = s.name;
        const firstTopic = (s.topics?.Beginner || [])[0] || s.name;
        el.lessonTopic.value = firstTopic;
        switchStudyTab("tutor");
      });
      el.studySubjectsGrid.appendChild(card);
    });

    // Weekly chart
    el.studyWeeklyChart.textContent = "";
    const maxCnt = Math.max(1, ...(ov.weekly_activity || []).map((w) => w.count));
    (ov.weekly_activity || []).forEach((w) => {
      const col = document.createElement("div");
      col.className = "week-col";
      const bar = document.createElement("div");
      bar.className = "week-bar";
      bar.style.height = `${Math.max(5, Math.round((w.count / maxCnt) * 76))}px`;
      bar.title = `${w.date}: ${w.count} activity`;
      const lbl = document.createElement("span");
      lbl.className = "week-label";
      lbl.textContent = w.label;
      col.append(bar, lbl);
      el.studyWeeklyChart.appendChild(col);
    });

    // Insights
    el.studyInsights.textContent = "";
    const p1 = document.createElement("p");
    p1.className = "subject-meta";
    p1.textContent = `Strengths: ${(ov.strengths || []).join(", ") || "Take a quiz to identify strengths"}`;
    const p2 = document.createElement("p");
    p2.className = "subject-meta";
    p2.textContent = `Focus areas: ${(ov.weaknesses || []).join(", ") || "None flagged yet"}`;
    el.studyInsights.append(p1, p2);

    // Recent activity
    const fillUl = (ulEl, rows, emptyMsg) => {
      ulEl.textContent = "";
      if (!rows.length) {
        const li = document.createElement("li");
        li.textContent = emptyMsg;
        ulEl.appendChild(li);
      } else {
        rows.forEach((txt) => {
          const li = document.createElement("li");
          li.textContent = txt;
          ulEl.appendChild(li);
        });
      }
    };
    fillUl(el.studyRecentList, (ov.recent_activity || []).slice(0, 6).map((a) => `${a.activity_date}: ${a.summary}`), "No learning activity yet.");
    fillUl(el.quizHistoryList, (ov.quiz_history || []).slice(0, 6).map((q) => `${q.subject} (${q.difficulty}): ${q.score}/${q.total_questions} (${q.percentage}%)`), "No quizzes attempted yet.");
    fillUl(el.interviewHistoryList, (ov.interview_history || []).slice(0, 5).map((i) => `${i.subject} — ${i.topic}: ${i.avg_score}/10`), "No mock interviews completed yet.");

    // Study plans
    el.studyPlanList.textContent = "";
    const plans = ov.study_plans || [];
    if (!plans.length) {
      el.studyPlanList.appendChild(makeEmptyEl("No study plans yet. Add one above or generate a revision schedule."));
    } else {
      plans.forEach((p) => {
        const card = document.createElement("div");
        card.className = `memory-card${p.completed ? " task-done" : ""}`;
        const top = document.createElement("div");
        top.className = "memory-card-top";
        const badge = document.createElement("span");
        badge.className = "memory-cat-badge";
        badge.textContent = p.subject;
        const dt = document.createElement("span");
        dt.className = "memory-date";
        dt.textContent = p.plan_date;
        top.append(badge, dt);
        const txt = document.createElement("p");
        txt.className = "memory-text";
        txt.textContent = p.topic;
        const actions = document.createElement("div");
        actions.className = "memory-actions";
        const tog = document.createElement("button");
        tog.className = "secondary-btn";
        tog.type = "button";
        tog.textContent = p.completed ? "Reopen" : "Mark Done";
        tog.addEventListener("click", async () => {
          await fetch(`/api/study/plans/${p.id}`, {
            method: "PUT",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ completed: !p.completed }),
          });
          loadStudyOverview();
        });
        const del = document.createElement("button");
        del.className = "danger-btn";
        del.type = "button";
        del.textContent = "Delete";
        del.addEventListener("click", async () => {
          if (!window.confirm(`Delete study plan '${p.topic}'?`)) return;
          await fetch(`/api/study/plans/${p.id}?confirmed=true`, { method: "DELETE" });
          loadStudyOverview();
        });
        actions.append(tog, del);
        card.append(top, txt, actions);
        el.studyPlanList.appendChild(card);
      });
    }
  }

  el.studyTabs.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-study-tab]");
    if (btn) switchStudyTab(btn.dataset.studyTab);
  });

  el.lessonForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    showStudyFeedback("Generating personalized lesson…");
    const res = await fetch("/api/study/lesson", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ subject: el.lessonSubject.value, topic: el.lessonTopic.value.trim(), difficulty: el.lessonDifficulty.value }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) { showStudyFeedback(data.detail || "Could not generate lesson.", true); return; }
    el.studyFeedback.hidden = true;
    state.currentLesson = data;
    el.lessonOutputTitle.textContent = `${data.subject} — ${data.topic} (${data.difficulty})`;
    el.lessonOutputBody.textContent = "";
    renderFormattedContent(el.lessonOutputBody, data.lesson || "");
    el.lessonOutput.hidden = false;
  });

  el.markTopicDoneBtn.addEventListener("click", async () => {
    if (!state.currentLesson) return;
    await fetch("/api/study/topic/complete", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ subject: state.currentLesson.subject, topic: state.currentLesson.topic, difficulty: state.currentLesson.difficulty, status: "completed" }),
    });
    showStudyFeedback(`Marked '${state.currentLesson.topic}' as completed!`);
    loadStudyOverview();
  });

  el.quizGenForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    showStudyFeedback("Generating fresh MCQ quiz…");
    const res = await fetch("/api/study/quiz/generate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ subject: el.quizSubject.value, topic: el.quizTopic.value.trim(), difficulty: el.quizDifficulty.value, num_questions: 4 }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) { showStudyFeedback(data.detail || "Could not generate quiz.", true); return; }
    el.studyFeedback.hidden = true;
    state.currentQuiz = data;
    el.quizArea.textContent = "";
    (data.questions || []).forEach((q, qIdx) => {
      const card = document.createElement("div");
      card.className = "memory-card";
      const qt = document.createElement("strong");
      qt.textContent = `Q${qIdx + 1}. ${q.question}`;
      const optsDiv = document.createElement("div");
      optsDiv.className = "quiz-options";
      q.options.forEach((opt, oIdx) => {
        const lbl = document.createElement("label");
        lbl.className = "quiz-opt";
        lbl.dataset.q = String(qIdx);
        lbl.dataset.o = String(oIdx);
        const radio = document.createElement("input");
        radio.type = "radio";
        radio.name = `quiz_q_${qIdx}`;
        radio.value = String(oIdx);
        lbl.append(radio, document.createTextNode(`${chrCode(oIdx)}) ${opt}`));
        optsDiv.appendChild(lbl);
      });
      const expEl = document.createElement("p");
      expEl.className = "subject-meta";
      expEl.id = `quiz_exp_${qIdx}`;
      card.append(qt, optsDiv, expEl);
      el.quizArea.appendChild(card);
    });
    const submitBtn = document.createElement("button");
    submitBtn.type = "button";
    submitBtn.className = "primary-btn";
    submitBtn.textContent = "Submit Quiz";
    submitBtn.addEventListener("click", async () => {
      const selected = (state.currentQuiz.questions || []).map((_, idx) => {
        const checked = el.quizArea.querySelector(`input[name="quiz_q_${idx}"]:checked`);
        return checked ? Number(checked.value) : -1;
      });
      const subRes = await fetch("/api/study/quiz/submit", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          subject: state.currentQuiz.subject,
          topic: state.currentQuiz.topic,
          difficulty: state.currentQuiz.difficulty,
          questions: state.currentQuiz.questions,
          selected_indices: selected,
        }),
      });
      const result = await subRes.json();
      showStudyFeedback(`Quiz Score: ${result.score}/${result.total} (${result.percentage}%)`);
      (result.details || []).forEach((d) => {
        el.quizArea.querySelectorAll(`.quiz-opt[data-q="${d.index}"]`).forEach((lbl) => {
          const o = Number(lbl.dataset.o);
          if (o === d.correct_index) lbl.classList.add("correct");
          else if (o === d.selected_index && !d.is_correct) lbl.classList.add("wrong");
        });
        const exp = document.getElementById(`quiz_exp_${d.index}`);
        if (exp) exp.textContent = d.explanation;
      });
      submitBtn.disabled = true;
      loadStudyOverview();
    });
    el.quizArea.appendChild(submitBtn);
  });

  function chrCode(idx) {
    return String.fromCharCode(65 + idx);
  }

  el.genProblemBtn.addEventListener("click", async () => {
    showStudyFeedback("Creating coding practice problem…");
    const res = await fetch("/api/study/code/problem", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ language: el.codeLang.value, difficulty: el.codeDifficulty.value, topic: el.codeTopic.value.trim() }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) { showStudyFeedback(data.detail || "Could not create problem.", true); return; }
    el.studyFeedback.hidden = true;
    el.codeProblemBody.textContent = "";
    renderFormattedContent(el.codeProblemBody, data.problem || "");
    el.codeProblemCard.hidden = false;
  });

  document.querySelectorAll("[data-code-mode]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const code = el.codeEditor.value.trim();
      if (!code) { showStudyFeedback("Paste some Python or Java code first.", true); return; }
      showStudyFeedback(`Reviewing code (${btn.dataset.codeMode}) safely…`);
      const res = await fetch("/api/study/code/review", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ language: el.codeLang.value, code, mode: btn.dataset.codeMode, problem_title: el.codeTopic.value.trim() || "Practice Code", difficulty: el.codeDifficulty.value }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) { showStudyFeedback(data.detail || "Code review failed.", true); return; }
      el.studyFeedback.hidden = true;
      el.codeFeedbackBody.textContent = "";
      renderFormattedContent(el.codeFeedbackBody, data.feedback || "");
      el.codeFeedbackCard.hidden = false;
      loadStudyOverview();
    });
  });

  el.interviewStartForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    showStudyFeedback("Starting mock interview…");
    const res = await fetch("/api/study/interview/start", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ subject: el.intSubject.value, topic: el.intTopic.value.trim(), total_questions: Number(el.intCount.value) }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) { showStudyFeedback(data.detail || "Could not start interview.", true); return; }
    el.studyFeedback.hidden = true;
    state.currentInterviewId = data.session_id;
    el.intProgressBadge.textContent = `Q${data.question_number}/${data.total_questions}`;
    el.intActiveTitle.textContent = `${data.subject} — ${data.topic}`;
    el.intQuestionText.textContent = data.question;
    el.intFeedbackBody.textContent = "";
    el.intAnswerInput.value = "";
    el.interviewActiveCard.hidden = false;
  });

  el.intMicBtn.addEventListener("click", async () => {
    if (state.listening) {
      if (activeVoiceTarget === "study" && activeRecognitionStop) {
        activeRecognitionStop();
      }
      return;
    }
    state.listening = true;
    activeVoiceTarget = "study";
    el.intMicBtn.classList.add("listening");
    updateBrowserVoiceStatus();
    try {
      showStudyFeedback("Listening for your interview answer… click mic again to stop.");
      const transcript = await listenInBrowser({
        onTranscript: (liveText) => {
          el.intAnswerInput.value = liveText;
        },
      });
      el.intAnswerInput.value = transcript;
      el.studyFeedback.hidden = true;
    } catch (error) {
      showStudyFeedback(error?.message || "Mic capture failed — type your answer.", true);
    } finally {
      state.listening = false;
      if (activeVoiceTarget === "study") activeVoiceTarget = null;
      el.intMicBtn.classList.remove("listening");
      updateBrowserVoiceStatus();
    }
  });

  el.intSubmitAnswerBtn.addEventListener("click", async () => {
    if (!state.currentInterviewId) return;
    const ans = el.intAnswerInput.value.trim();
    if (!ans) { showStudyFeedback("Type or speak an answer first.", true); return; }
    showStudyFeedback("Evaluating your answer…");
    const res = await fetch("/api/study/interview/answer", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ session_id: state.currentInterviewId, answer: ans }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) { showStudyFeedback(data.detail || "Evaluation failed.", true); return; }
    el.studyFeedback.hidden = true;
    el.intFeedbackBody.textContent = "";
    renderFormattedContent(
      el.intFeedbackBody,
      data.completed
        ? `${data.feedback}\n\n---\n**${data.final_report.report}**`
        : data.feedback
    );
    el.intAnswerInput.value = "";
    if (data.completed) {
      state.currentInterviewId = null;
      el.intProgressBadge.textContent = "Completed";
      loadStudyOverview();
    } else {
      el.intProgressBadge.textContent = `Q${data.question_number}/${data.total_questions}`;
      el.intQuestionText.textContent = data.next_question;
    }
  });

  el.planForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const res = await fetch("/api/study/plans", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ subject: el.planSubject.value, topic: el.planTopic.value.trim(), plan_date: el.planDate.value }),
    });
    if (res.ok) { el.planTopic.value = ""; loadStudyOverview(); }
    else { showStudyFeedback("Could not add study plan.", true); }
  });

  el.genRevisionBtn.addEventListener("click", async () => {
    const res = await fetch("/api/study/plans/revision", { method: "POST" });
    if (res.ok) { showStudyFeedback("Generated spaced revision schedule (+1, +3, +7 days)!"); loadStudyOverview(); }
  });

  /* ---------- Phase 7: Career & Placement Assistant UI ---------- */
  function showCareerFeedback(text, isError = false) {
    el.careerFeedback.textContent = text;
    el.careerFeedback.classList.toggle("error", isError);
    el.careerFeedback.hidden = false;
  }

  el.careerTabs.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-career-tab]");
    if (!btn) return;
    state.activeCareerTab = btn.dataset.careerTab;
    el.careerTabs.querySelectorAll("[data-career-tab]").forEach((b) => b.classList.toggle("active", b === btn));
    document.querySelectorAll("#view-career .life-panel").forEach((p) => p.classList.toggle("active", p.id === `career-${state.activeCareerTab}`));
    loadCareerOverview();
  });

  async function loadCareerOverview() {
    const res = await fetch("/api/career/overview");
    if (!res.ok) return;
    const ov = await res.json();
    el.navCareerPct.textContent = `${ov.readiness_pct || 0}%`;

    // KPIs
    el.careerKpis.textContent = "";
    [
      ["Placement Readiness", `${ov.readiness_pct}%`],
      ["Skill Average", `${ov.avg_skill_pct}%`],
      ["Job Applications", String((ov.jobs || []).length)],
      ["Projects", String((ov.projects || []).length)],
    ].forEach(([lbl, val]) => {
      const card = document.createElement("div");
      card.className = "stat-card";
      const sp = document.createElement("span"); sp.textContent = lbl;
      const st = document.createElement("strong"); st.textContent = val;
      card.append(sp, st);
      el.careerKpis.appendChild(card);
    });

    el.careerDeadlines.textContent = "";
    const dls = ov.upcoming_deadlines || [];
    if (!dls.length) {
      const li = document.createElement("li"); li.textContent = "No upcoming deadlines."; el.careerDeadlines.appendChild(li);
    } else {
      dls.forEach((d) => { const li = document.createElement("li"); li.textContent = `${d.date} • ${d.type}: ${d.title}`; el.careerDeadlines.appendChild(li); });
    }

    el.careerResumeMeta.textContent = ov.resume_meta
      ? `Last reviewed: ${ov.resume_meta.last_reviewed_at} (${ov.resume_meta.target_role}, mode: ${ov.resume_meta.last_mode})`
      : "No resume reviewed yet. Go to Resume tab to analyze privately.";

    el.careerTracksSummary.textContent = "";
    Object.entries(ov.placement_tracks || {}).forEach(([track, topics]) => {
      const p = document.createElement("p");
      p.className = "subject-meta";
      p.textContent = `${track}: ${topics.join(", ")}`;
      el.careerTracksSummary.appendChild(p);
    });

    // Goals
    el.careerGoalsList.textContent = "";
    (ov.goals || []).forEach((g) => {
      const card = document.createElement("div"); card.className = "memory-card";
      const top = document.createElement("div"); top.className = "memory-card-top";
      const b = document.createElement("span"); b.className = "memory-cat-badge"; b.textContent = `${g.progress_pct}%`;
      const t = document.createElement("strong"); t.textContent = g.title;
      top.append(b, t);
      const meta = document.createElement("p"); meta.className = "subject-meta";
      meta.textContent = `Role: ${g.target_role || "—"} • Companies: ${g.preferred_companies || "—"}`;
      const actions = document.createElement("div"); actions.className = "memory-actions";
      const del = document.createElement("button"); del.className = "danger-btn"; del.type = "button"; del.textContent = "Delete";
      del.addEventListener("click", () => confirmDeleteApi(`/api/career/goals/${g.id}`, `goal #${g.id}`, loadCareerOverview));
      actions.append(del);
      card.append(top, meta, actions); el.careerGoalsList.appendChild(card);
    });

    // Milestones
    el.careerMilestonesList.textContent = "";
    (ov.milestones || []).forEach((m) => {
      const card = document.createElement("div"); card.className = `memory-card${m.completed ? " task-done" : ""}`;
      const top = document.createElement("div"); top.className = "memory-card-top";
      const b = document.createElement("span"); b.className = "memory-cat-badge"; b.textContent = m.track;
      const d = document.createElement("span"); d.className = "memory-date"; d.textContent = m.target_date || "";
      top.append(b, d);
      const p = document.createElement("p"); p.className = "memory-text"; p.textContent = m.title;
      const actions = document.createElement("div"); actions.className = "memory-actions";
      const tog = document.createElement("button"); tog.className = "secondary-btn"; tog.type = "button"; tog.textContent = m.completed ? "Reopen" : "Complete";
      tog.addEventListener("click", async () => {
        await fetch(`/api/career/milestones/${m.id}`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ completed: !m.completed }) });
        loadCareerOverview();
      });
      const del = document.createElement("button"); del.className = "danger-btn"; del.type = "button"; del.textContent = "Delete";
      del.addEventListener("click", () => confirmDeleteApi(`/api/career/milestones/${m.id}`, `milestone #${m.id}`, loadCareerOverview));
      actions.append(tog, del);
      card.append(top, p, actions); el.careerMilestonesList.appendChild(card);
    });

    // Jobs
    el.jobsList.textContent = "";
    (ov.jobs || []).forEach((j) => {
      const card = document.createElement("div"); card.className = "memory-card";
      const top = document.createElement("div"); top.className = "memory-card-top";
      const b = document.createElement("span"); b.className = "memory-cat-badge"; b.textContent = j.status;
      const title = document.createElement("strong"); title.textContent = `${j.company} — ${j.job_title}`;
      top.append(b, title);
      const actions = document.createElement("div"); actions.className = "memory-actions";
      const sel = document.createElement("select"); sel.className = "styled-select";
      (ov.job_statuses || []).forEach((st) => {
        const opt = document.createElement("option"); opt.value = st; opt.textContent = st; if (st === j.status) opt.selected = true; sel.appendChild(opt);
      });
      sel.addEventListener("change", async () => {
        await fetch(`/api/career/jobs/${j.id}`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ status: sel.value }) });
        loadCareerOverview();
      });
      const del = document.createElement("button"); del.className = "danger-btn"; del.type = "button"; del.textContent = "Delete";
      del.addEventListener("click", () => confirmDeleteApi(`/api/career/jobs/${j.id}`, `application #${j.id}`, loadCareerOverview));
      actions.append(sel, del);
      card.append(top, actions); el.jobsList.appendChild(card);
    });

    // Skills
    el.skillsList.textContent = "";
    (ov.skills || []).forEach((s) => {
      const card = document.createElement("div"); card.className = "memory-card";
      const top = document.createElement("div"); top.className = "memory-card-top";
      const b = document.createElement("span"); b.className = "memory-cat-badge"; b.textContent = s.category;
      const nm = document.createElement("strong"); nm.textContent = `${s.name} — ${s.proficiency}%`;
      const del = document.createElement("button"); del.className = "danger-btn"; del.type = "button"; del.textContent = "Delete";
      del.addEventListener("click", () => confirmDeleteApi(`/api/career/skills/${s.id}`, `skill '${s.name}'`, loadCareerOverview));
      top.append(b, nm, del);
      const track = document.createElement("div"); track.className = "progress-track";
      const fill = document.createElement("div"); fill.className = "progress-fill"; fill.style.width = `${s.proficiency}%`;
      track.appendChild(fill);
      card.append(top, track); el.skillsList.appendChild(card);
    });

    // Interview History
    el.cIntHistory.textContent = "";
    (ov.interviews || []).forEach((i) => {
      const li = document.createElement("li");
      li.textContent = `${i.interview_type} (${i.difficulty}) — ${i.topic}: ${i.avg_score}/10`;
      el.cIntHistory.appendChild(li);
    });

    // Projects
    el.projectsList.textContent = "";
    (ov.projects || []).forEach((p) => {
      const card = document.createElement("div"); card.className = "memory-card";
      const top = document.createElement("div"); top.className = "memory-card-top";
      const b = document.createElement("span"); b.className = "memory-cat-badge"; b.textContent = p.status;
      const nm = document.createElement("strong"); nm.textContent = p.name;
      top.append(b, nm);
      const meta = document.createElement("p"); meta.className = "subject-meta"; meta.textContent = `${p.description || ""} ${p.technologies ? `• ${p.technologies}` : ""}`;
      const actions = document.createElement("div"); actions.className = "memory-actions";
      const impBtn = document.createElement("button"); impBtn.className = "secondary-btn"; impBtn.type = "button"; impBtn.textContent = "Improve Bullets";
      impBtn.addEventListener("click", async () => {
        const r = await fetch(`/api/career/projects/${p.id}/improve?mode=description`, { method: "POST" });
        const d = await r.json(); el.projOutputBody.textContent = ""; renderFormattedContent(el.projOutputBody, d.output || ""); el.projOutputCard.hidden = false;
      });
      const rdBtn = document.createElement("button"); rdBtn.className = "secondary-btn"; rdBtn.type = "button"; rdBtn.textContent = "README Draft";
      rdBtn.addEventListener("click", async () => {
        const r = await fetch(`/api/career/projects/${p.id}/improve?mode=readme`, { method: "POST" });
        const d = await r.json(); el.projOutputBody.textContent = ""; renderFormattedContent(el.projOutputBody, d.output || ""); el.projOutputCard.hidden = false;
      });
      const del = document.createElement("button"); del.className = "danger-btn"; del.type = "button"; del.textContent = "Delete";
      del.addEventListener("click", () => confirmDeleteApi(`/api/career/projects/${p.id}`, `project '${p.name}'`, loadCareerOverview));
      actions.append(impBtn, rdBtn, del);
      card.append(top, meta, actions); el.projectsList.appendChild(card);
    });
  }

  el.careerGoalForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    await fetch("/api/career/goals", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ title: el.goalTitle.value.trim(), target_role: el.goalRole.value.trim(), preferred_companies: el.goalCompanies.value.trim(), progress_pct: 10 }) });
    el.goalTitle.value = ""; loadCareerOverview();
  });
  el.milestoneForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    await fetch("/api/career/milestones", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ track: el.msTrack.value, title: el.msTitle.value.trim(), target_date: el.msDate.value || null }) });
    el.msTitle.value = ""; loadCareerOverview();
  });
  el.analyzeResumeBtn.addEventListener("click", async () => {
    showCareerFeedback("Reviewing resume privately…");
    const res = await fetch("/api/career/resume/assist", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ resume_text: el.resumeText.value, target_role: el.resumeRole.value, mode: el.resumeMode.value }) });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) { showCareerFeedback(data.detail || "Resume review failed.", true); return; }
    el.careerFeedback.hidden = true; el.resumeOutputBody.textContent = ""; renderFormattedContent(el.resumeOutputBody, data.feedback || ""); el.resumeOutputCard.hidden = false; loadCareerOverview();
  });
  el.uploadResumeBtn.addEventListener("click", async () => {
    const f = el.resumeFile.files?.[0];
    if (!f) { showCareerFeedback("Select a .txt, .md, or .pdf resume file first.", true); return; }
    showCareerFeedback("Reading & reviewing uploaded resume privately…");
    const fd = new FormData(); fd.append("file", f); fd.append("target_role", el.resumeRole.value); fd.append("mode", el.resumeMode.value);
    const res = await fetch("/api/career/resume/upload", { method: "POST", body: fd });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) { showCareerFeedback(data.detail || "Upload analysis failed.", true); return; }
    el.careerFeedback.hidden = true; el.resumeOutputBody.textContent = ""; renderFormattedContent(el.resumeOutputBody, data.feedback || ""); el.resumeOutputCard.hidden = false; loadCareerOverview();
  });
  el.jobSearchForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    showCareerFeedback("Searching live job & internship sources…");
    const res = await fetch("/api/career/jobs/search", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ query: el.jobSearchQuery.value.trim() }) });
    const data = await res.json().catch(() => ({}));
    el.careerFeedback.hidden = true;
    el.jobSearchResults.textContent = "";
    const note = document.createElement("p"); note.className = "subject-meta"; note.textContent = data.note || ""; el.jobSearchResults.appendChild(note);
    (data.opportunities || []).forEach((o) => {
      const card = document.createElement("div"); card.className = "memory-card";
      const a = document.createElement("a"); a.className = "source-chip"; a.href = o.url; a.target = "_blank"; a.rel = "noopener noreferrer"; a.textContent = o.source || "Source";
      const p = document.createElement("p"); p.className = "memory-text"; p.textContent = o.title;
      card.append(p, a); el.jobSearchResults.appendChild(card);
    });
  });
  el.jobAddForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    await fetch("/api/career/jobs", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ company: el.jobCompany.value.trim(), job_title: el.jobTitle.value.trim(), status: el.jobStatus.value }) });
    el.jobCompany.value = ""; el.jobTitle.value = ""; loadCareerOverview();
  });
  el.skillForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    await fetch("/api/career/skills", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name: el.skillName.value.trim(), category: el.skillCategory.value, proficiency: Number(el.skillProf.value) }) });
    el.skillName.value = ""; loadCareerOverview();
  });
  el.skillGapForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    showCareerFeedback("Analyzing skill gap…");
    const res = await fetch("/api/career/skill-gap", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ required_skills: el.gapRequired.value, target_role: el.gapRole.value }) });
    const data = await res.json().catch(() => ({}));
    el.careerFeedback.hidden = true;
    el.gapOutputBody.textContent = "";
    const summary = `**Match: ${data.match_pct}%**\n\n**Matched:** ${(data.matched_skills || []).map((m) => `${m.skill} (${m.proficiency}%)`).join(", ") || "None"}\n\n**Missing / Focus:** ${(data.missing_skills || []).map((m) => `${m.skill} [${m.priority}]`).join(", ") || "None"}\n\n${data.roadmap || ""}`;
    renderFormattedContent(el.gapOutputBody, summary);
    el.gapOutputCard.hidden = false;
  });
  el.cIntStartForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const res = await fetch("/api/career/interview/start", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ interview_type: el.cIntType.value, topic: el.cIntTopic.value.trim(), company: el.cIntCompany.value.trim(), total_questions: 3 }) });
    const d = await res.json().catch(() => ({}));
    if (!res.ok) { showCareerFeedback(d.detail || "Could not start interview.", true); return; }
    state.currentCareerInterviewId = d.session_id;
    el.cIntBadge.textContent = `Q${d.question_number}/${d.total_questions}`;
    el.cIntMeta.textContent = `${d.interview_type} • ${d.difficulty} (adaptive)`;
    el.cIntQuestion.textContent = d.question; el.cIntFeedback.textContent = ""; el.cIntAnswer.value = ""; el.cIntActiveCard.hidden = false;
  });
  el.cIntMicBtn.addEventListener("click", async () => {
    if (state.listening) {
      if (activeVoiceTarget === "career" && activeRecognitionStop) {
        activeRecognitionStop();
      }
      return;
    }
    state.listening = true;
    activeVoiceTarget = "career";
    el.cIntMicBtn.classList.add("listening");
    updateBrowserVoiceStatus();
    try {
      showCareerFeedback("Listening for your interview answer… click mic again to stop.");
      const transcript = await listenInBrowser({
        onTranscript: (liveText) => {
          el.cIntAnswer.value = liveText;
        },
      });
      el.cIntAnswer.value = transcript;
      el.careerFeedback.hidden = true;
    } catch (error) {
      showCareerFeedback(error?.message || "Microphone failed. Please type your answer.", true);
    } finally {
      state.listening = false;
      if (activeVoiceTarget === "career") activeVoiceTarget = null;
      el.cIntMicBtn.classList.remove("listening");
      updateBrowserVoiceStatus();
    }
  });
  el.cIntSubmitBtn.addEventListener("click", async () => {
    if (!state.currentCareerInterviewId) return;
    const res = await fetch("/api/career/interview/answer", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ session_id: state.currentCareerInterviewId, answer: el.cIntAnswer.value.trim() }) });
    const d = await res.json().catch(() => ({}));
    if (!res.ok) { showCareerFeedback(d.detail || "Evaluation failed.", true); return; }
    el.cIntFeedback.textContent = ""; renderFormattedContent(el.cIntFeedback, d.completed ? `${d.feedback}\n\n---\n${d.final_report}` : d.feedback); el.cIntAnswer.value = "";
    if (d.completed) { state.currentCareerInterviewId = null; el.cIntBadge.textContent = "Completed"; loadCareerOverview(); }
    else { el.cIntBadge.textContent = `Q${d.question_number}/${d.total_questions}`; el.cIntQuestion.textContent = d.next_question; }
  });
  el.projectForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    await fetch("/api/career/projects", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name: el.projName.value.trim(), technologies: el.projTech.value.trim(), github_url: el.projGithub.value.trim(), description: el.projDesc.value.trim(), status: "In Progress" }) });
    el.projName.value = ""; el.projDesc.value = ""; loadCareerOverview();
  });

  /* ---------- Phase 8: Automation Engine UI ---------- */
  function showAutoFeedback(text, isError = false) {
    el.autoFeedback.textContent = text;
    el.autoFeedback.classList.toggle("error", isError);
    el.autoFeedback.hidden = false;
  }

  el.autoTabs.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-auto-tab]");
    if (!btn) return;
    state.activeAutoTab = btn.dataset.autoTab;
    el.autoTabs.querySelectorAll("[data-auto-tab]").forEach((b) => b.classList.toggle("active", b === btn));
    document.querySelectorAll("#view-automation .life-panel").forEach((p) => p.classList.toggle("active", p.id === `auto-${state.activeAutoTab}`));
    loadAutomationOverview();
  });

  async function loadAutomationOverview() {
    const res = await fetch("/api/automation/overview");
    if (!res.ok) return;
    const ov = await res.json();
    el.navAutoCount.textContent = String(ov.active_count || 0);

    el.autoKpis.textContent = "";
    [
      ["Timezone", ov.timezone || "Asia/Kolkata"],
      ["Active Jobs", `${ov.active_count}/${ov.total_count}`],
      ["Successful Runs", String(ov.success_count || 0)],
      ["Failed / Blocked", String(ov.failure_count || 0)],
    ].forEach(([lbl, val]) => {
      const card = document.createElement("div");
      card.className = "stat-card";
      const sp = document.createElement("span"); sp.textContent = lbl;
      const st = document.createElement("strong"); st.textContent = val;
      card.append(sp, st);
      el.autoKpis.appendChild(card);
    });

    el.autoJobsList.textContent = "";
    const jobs = ov.jobs || [];
    if (!jobs.length) {
      el.autoJobsList.appendChild(makeEmptyEl("No automations yet. Create one above or say 'Create a daily study automation'."));
    } else {
      jobs.forEach((j) => {
        const card = document.createElement("div");
        card.className = `memory-card${j.enabled ? "" : " task-done"}`;
        const top = document.createElement("div");
        top.className = "memory-card-top";
        const b = document.createElement("span");
        b.className = "memory-cat-badge";
        b.textContent = `${j.enabled ? "ACTIVE" : "PAUSED"} • ${j.trigger_type}`;
        const nm = document.createElement("strong");
        nm.textContent = j.name;
        const dt = document.createElement("span");
        dt.className = "memory-date";
        dt.textContent = `Next: ${j.next_run_at || "—"}`;
        top.append(b, nm, dt);

        const meta = document.createElement("p");
        meta.className = "subject-meta";
        const actionLabel = j.action_config?.steps
          ? `${j.action_config.steps.length}-step workflow`
          : (j.action_config?.action || "task");
        meta.textContent = `Schedule: ${j.schedule_value} • Action: ${actionLabel} • Last: ${j.last_status}${j.last_run_at ? ` (${j.last_run_at})` : ""}`;

        const actions = document.createElement("div");
        actions.className = "memory-actions";
        const runBtn = document.createElement("button");
        runBtn.className = "secondary-btn";
        runBtn.type = "button";
        runBtn.textContent = "Run Now";
        runBtn.addEventListener("click", async () => {
          showAutoFeedback(`Running '${j.name}'…`);
          const r = await fetch(`/api/automation/jobs/${j.id}/run`, { method: "POST" });
          const d = await r.json().catch(() => ({}));
          if (r.ok && d.status === "success") showAutoFeedback(`Completed '${j.name}': ${(d.output || "").slice(0, 140)}`);
          else showAutoFeedback(d.error || d.detail || `Run status: ${d.status}`, true);
          loadAutomationOverview();
        });

        const togBtn = document.createElement("button");
        togBtn.className = "secondary-btn";
        togBtn.type = "button";
        togBtn.textContent = j.enabled ? "Pause" : "Resume";
        togBtn.addEventListener("click", async () => {
          await fetch(`/api/automation/jobs/${j.id}/toggle`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ enabled: !j.enabled }),
          });
          showAutoFeedback(`${j.enabled ? "Paused" : "Resumed"} '${j.name}'.`);
          loadAutomationOverview();
        });

        const delBtn = document.createElement("button");
        delBtn.className = "danger-btn";
        delBtn.type = "button";
        delBtn.textContent = "Delete";
        delBtn.addEventListener("click", async () => {
          if (!window.confirm(`Delete automation '${j.name}'?`)) return;
          const r = await fetch(`/api/automation/jobs/${j.id}?confirmed=true`, { method: "DELETE" });
          if (r.ok) { showAutoFeedback(`Deleted '${j.name}'.`); loadAutomationOverview(); refreshStatus(); }
          else showAutoFeedback("Could not delete automation.", true);
        });

        actions.append(runBtn, togBtn, delBtn);
        card.append(top, meta, actions);
        el.autoJobsList.appendChild(card);
      });
    }

    el.autoLogsList.textContent = "";
    const logs = ov.logs || [];
    if (!logs.length) {
      el.autoLogsList.appendChild(makeEmptyEl("No execution logs yet."));
    } else {
      logs.forEach((lg) => {
        const card = document.createElement("div");
        card.className = "memory-card";
        const top = document.createElement("div");
        top.className = "memory-card-top";
        const b = document.createElement("span");
        b.className = "memory-cat-badge";
        b.textContent = `${lg.status.toUpperCase()} • ${lg.permission_level}`;
        const nm = document.createElement("strong");
        nm.textContent = lg.automation_name;
        const dt = document.createElement("span");
        dt.className = "memory-date";
        dt.textContent = lg.executed_at;
        top.append(b, nm, dt);
        const body = document.createElement("p");
        body.className = "subject-meta";
        body.textContent = lg.error_message || lg.output_summary || lg.action_type;
        card.append(top, body);
        el.autoLogsList.appendChild(card);
      });
    }
  }

  el.autoCreateForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const actionVal = el.autoAction.value;
    const isWorkflow = actionVal === "daily_study_workflow";
    const actionCfg = isWorkflow
      ? { steps: [{ action: "daily_study_workflow" }, { action: "pending_tasks_summary" }] }
      : { action: actionVal, message: el.autoName.value.trim() };
    const res = await fetch("/api/automation/jobs", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        name: el.autoName.value.trim(),
        automation_type: isWorkflow ? "workflow" : "scheduled",
        trigger_type: el.autoTrigger.value,
        schedule_value: el.autoSchedule.value.trim(),
        action_config: actionCfg,
      }),
    });
    const d = await res.json().catch(() => ({}));
    if (!res.ok) { showAutoFeedback(d.detail || "Could not create automation.", true); return; }
    el.autoName.value = "";
    showAutoFeedback(`Created '${d.job.name}' (next run: ${d.job.next_run_at || "—"}).`);
    loadAutomationOverview();
    refreshStatus();
  });

  document.querySelectorAll("[data-auto-report]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const r = await fetch(`/api/automation/reports/${btn.dataset.autoReport}`);
      const d = await r.json().catch(() => ({}));
      if (!r.ok) { showAutoFeedback(d.detail || "Could not generate report.", true); return; }
      el.autoReportTitle.textContent = d.title || "Report";
      el.autoReportBody.textContent = "";
      renderFormattedContent(el.autoReportBody, d.summary || "");
      el.autoReportCard.hidden = false;
    });
  });

  el.autoPreviewFilesBtn.addEventListener("click", async () => {
    const folder = el.autoFolderInput.value.trim();
    const r = await fetch("/api/automation/files/preview", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ folder }),
    });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) { showAutoFeedback(d.detail || "Preview failed.", true); el.autoApplyFilesBtn.disabled = true; return; }
    state.lastFilePreviewFolder = folder;
    el.autoApplyFilesBtn.disabled = (d.file_count || 0) === 0;
    const lines = [
      `**Dry-Run Preview:** \`${d.folder}\` (${d.file_count} file(s), ${d.duplicates.length} duplicate group(s))`,
      "",
    ];
    if (d.duplicates.length) {
      lines.push("**Duplicates detected (SHA-256):** " + d.duplicates.map((grp) => grp.join(" = ")).join(" | "));
      lines.push("");
    }
    if (d.suggested_moves.length) {
      lines.push("**Suggested organization (no files moved yet):**");
      d.suggested_moves.slice(0, 20).forEach((m) => lines.push(`- \`${m.file}\` → \`${m.destination}\``));
    } else {
      lines.push("No loose files to organize in this folder.");
    }
    el.autoFilesBody.textContent = "";
    renderFormattedContent(el.autoFilesBody, lines.join("\n"));
    el.autoFilesCard.hidden = false;
    loadAutomationOverview();
  });

  el.autoApplyFilesBtn.addEventListener("click", async () => {
    const folder = state.lastFilePreviewFolder ?? el.autoFolderInput.value.trim();
    if (!window.confirm(`Move files inside '${folder || "data/"}' into category folders? No files will be deleted.`)) return;
    const r = await fetch("/api/automation/files/apply", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ folder, approved: true }),
    });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) { showAutoFeedback(d.detail || "Move blocked.", true); return; }
    showAutoFeedback(`Organized ${d.moved_count} file(s) safely.`);
    el.autoApplyFilesBtn.disabled = true;
    el.autoFilesCard.hidden = true;
    loadAutomationOverview();
  });

  el.autoRefreshLogsBtn.addEventListener("click", loadAutomationOverview);

  async function pollAutomationNotifications() {
    if (!state.notificationsEnabled) return;
    try {
      const res = await fetch("/api/automation/notifications");
      if (!res.ok) return;
      const data = await res.json();
      (data.notifications || []).forEach((n) => {
        showToast(`${n.title}: ${n.message}`);
      });
    } catch {
      /* ignore background poll failures */
    }
  }

  /* ---------- Phase 9: Theme, Home Dashboard, Global Search & Voice Stage ---------- */
  function applyTheme(themeName) {
    state.theme = themeName === "light" ? "light" : "dark";
    document.documentElement.setAttribute("data-theme", state.theme);
    if (el.setTheme) el.setTheme.value = state.theme;
    try {
      localStorage.setItem("manii_theme", state.theme);
    } catch {
      /* ignore */
    }
  }

  function updateDashClock() {
    if (!el.dashClock || !el.dashGreeting) return;
    const now = new Date();
    const h = now.getHours();
    const greet = h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening";
    el.dashGreeting.textContent = `${greet} — Welcome to NEXORA AI`;
    el.dashClock.textContent = now.toLocaleString(undefined, {
      weekday: "long",
      year: "numeric",
      month: "long",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
    });
  }

  function fillDashList(listEl, items, emptyText, renderer) {
    listEl.textContent = "";
    if (!items || !items.length) {
      const li = document.createElement("li");
      li.className = "empty-row";
      li.textContent = emptyText;
      listEl.appendChild(li);
      return;
    }
    items.forEach((item) => listEl.appendChild(renderer(item)));
  }

  async function loadDashboard() {
    updateDashClock();
    try {
      const res = await fetch("/api/dashboard/overview");
      if (!res.ok) throw new Error("Dashboard API unavailable");
      const d = await res.json();

      // KPIs (100% real SQLite)
      el.dashKpis.textContent = "";
      [
        ["Tasks", `${d.tasks.completed}/${d.tasks.total}`, `${d.tasks.pending} pending`],
        ["Active Reminders", String(d.reminders.active_count), d.reminders.available ? "SQLite synced" : "Unavailable"],
        ["Study Progress", `${d.study.overall_progress_pct}%`, `${d.study.topics_completed}/${d.study.total_topics} topics • ${d.study.sessions_7d} sessions (7d)`],
        ["Career Readiness", `${d.career.readiness_pct}%`, `${d.career.jobs_count} jobs • ${d.career.projects_count} projects`],
        ["Active Automations", `${d.automation.active_count}/${d.automation.total_count}`, d.automation.timezone || "Asia/Kolkata"],
        ["Saved Memories", String(d.memories_count), `${d.notes_count} notes`],
      ].forEach(([lbl, val, sub]) => {
        const card = document.createElement("div");
        card.className = "stat-card";
        const sp = document.createElement("span"); sp.textContent = lbl;
        const st = document.createElement("strong"); st.textContent = val;
        const sm = document.createElement("span"); sm.textContent = sub;
        card.append(sp, st, sm);
        el.dashKpis.appendChild(card);
      });

      // Task Completion Donut (pure CSS conic-gradient + labeled color dots)
      const pct = d.tasks.total > 0 ? Math.round((d.tasks.completed / d.tasks.total) * 100) : 0;
      el.dashTaskDonut.style.setProperty("--pct", `${pct}%`);
      el.dashTaskDonut.setAttribute("data-label", d.tasks.total > 0 ? `${pct}%` : "—");
      el.dashTaskLegend.textContent = "";
      if (d.tasks.total === 0) {
        const p = document.createElement("span");
        p.className = "subject-meta";
        p.textContent = "No tasks created yet.";
        el.dashTaskLegend.appendChild(p);
      } else {
        [
          ["ok", `Completed: ${d.tasks.completed}`],
          ["muted", `Pending: ${d.tasks.pending}`],
          ["cyan", `Total: ${d.tasks.total}`],
        ].forEach(([dotCls, txt]) => {
          const row = document.createElement("span");
          row.className = "legend-row";
          const dot = document.createElement("span");
          dot.className = `legend-dot ${dotCls}`;
          row.append(dot, document.createTextNode(txt));
          el.dashTaskLegend.appendChild(row);
        });
      }

      // 7-day Study Sessions Bar Chart (with value labels + clear formula)
      el.dashStudyChart.textContent = "";
      const weekly = d.study.weekly_activity || [];
      const maxS = Math.max(1, ...weekly.map((w) => w.count));
      weekly.forEach((w) => {
        const col = document.createElement("div");
        col.className = "week-col";
        const valEl = document.createElement("span");
        valEl.className = "week-val";
        valEl.textContent = String(w.count);
        const bar = document.createElement("div");
        bar.className = "week-bar";
        bar.style.height = `${w.count > 0 ? Math.max(8, Math.round((w.count / maxS) * 62)) : 3}px`;
        bar.style.opacity = w.count > 0 ? "1" : "0.28";
        bar.title = `${w.date}: ${w.count} session(s)`;
        const lbl = document.createElement("span");
        lbl.className = "week-label";
        lbl.textContent = w.label;
        col.append(valEl, bar, lbl);
        el.dashStudyChart.appendChild(col);
      });
      if (el.dashStudyEmpty) el.dashStudyEmpty.hidden = d.study.sessions_7d > 0;
      el.dashStudyNote.textContent =
        `Topic Progress: ${d.study.topics_completed}/${d.study.total_topics} completed → ${d.study.overall_progress_pct}% ` +
        `(Completed ÷ Curriculum Topics across 9 subjects). Quizzes: ${d.study.quiz_count} (avg ${d.study.avg_quiz_pct}%). ` +
        `Study duration in hours is not tracked yet.`;

      // Career & Automation Health (explicit empty state when 0 runs)
      el.dashCareerBarLabel.textContent = `Career readiness: ${d.career.readiness_pct}% • Skills avg: ${d.career.avg_skill_pct}%`;
      el.dashCareerBar.style.width = `${d.career.readiness_pct}%`;
      const totalRuns = d.automation.success_count + d.automation.failure_count;
      const okPct = totalRuns > 0 ? Math.round((d.automation.success_count / totalRuns) * 100) : 0;
      const errPct = totalRuns > 0 ? 100 - okPct : 0;
      el.dashAutoBarLabel.textContent =
        totalRuns > 0
          ? `Automation runs: ${d.automation.success_count} ok / ${d.automation.failure_count} failed (${okPct}% success)`
          : "Automation runs: No executions recorded yet.";
      el.dashAutoBarOk.style.width = `${okPct}%`;
      el.dashAutoBarErr.style.width = `${errPct}%`;

      // Tasks Due Today (or next pending)
      const taskItems = d.tasks.due_today.length ? d.tasks.due_today : (d.tasks.pending_preview || []);
      fillDashList(
        el.dashTasksList,
        taskItems,
        "No pending tasks right now.",
        (t) => {
          const li = document.createElement("li");
          const s1 = document.createElement("span"); s1.textContent = t.title;
          const b = document.createElement("span"); b.className = `memory-cat-badge prio-${t.priority}`; b.textContent = t.due_date || t.priority;
          li.append(s1, b);
          return li;
        }
      );

      // Pending Reminders
      fillDashList(
        el.dashRemindersList,
        d.reminders.upcoming,
        "No active reminders scheduled.",
        (r) => {
          const li = document.createElement("li");
          const s1 = document.createElement("span"); s1.textContent = r.message;
          const b = document.createElement("span"); b.className = "memory-date"; b.textContent = r.due_at;
          li.append(s1, b);
          return li;
        }
      );

      // Active Automations & recent execution history
      const autoRows = (d.automation.active_jobs || []).map((j) => ({
        title: j.name,
        meta: `${j.trigger_type} • next ${j.next_run_at || "—"}`,
      }));
      fillDashList(
        el.dashAutosList,
        autoRows,
        "No active automations.",
        (a) => {
          const li = document.createElement("li");
          const s1 = document.createElement("span"); s1.textContent = a.title;
          const b = document.createElement("span"); b.className = "memory-date"; b.textContent = a.meta;
          li.append(s1, b);
          return li;
        }
      );

      // Store dashboard snapshot & render unified Recent Activity & Conversations feed
      state.lastDashboardData = d;
      renderRecentActivityFeed();

      // Update sidebar live pills too
      el.navTaskCount.textContent = String(d.tasks.pending);
      if (el.navRemCount) el.navRemCount.textContent = String(d.reminders.active_count);
      el.navMemoryCount.textContent = String(d.memories_count);
      el.navStudyStreak.textContent = `${d.study.streak_days}d`;
      el.navCareerPct.textContent = `${d.career.readiness_pct}%`;
      el.navAutoCount.textContent = String(d.automation.active_count);
    } catch {
      el.dashFeedback.textContent = "Could not load live dashboard data. Ensure the NEXORA AI backend is running.";
      el.dashFeedback.classList.add("error");
      el.dashFeedback.hidden = false;
    }
  }

  function renderRecentActivityFeed() {
    const d = state.lastDashboardData;
    if (!d || !el.dashConvsList) return;
    const filter = state.activeActivityFilter || "all";
    const items = [];
    if (filter === "all" || filter === "chat") {
      (d.recent_conversations || []).forEach((c) => {
        items.push({ kind: "chat", badge: `Chat • ${c.role}`, meta: c.timestamp, text: c.text });
      });
    }
    if (filter === "all" || filter === "automation") {
      (d.automation?.recent_logs || []).forEach((lg) => {
        items.push({
          kind: "automation",
          badge: `Auto • ${lg.status}`,
          meta: lg.executed_at || "",
          text: `${lg.automation_name}: ${lg.error_message || lg.output_summary || lg.action_type}`.slice(0, 120),
        });
      });
    }
    if (filter === "all" || filter === "study") {
      (d.study?.recent_activity || []).forEach((sa) => {
        items.push({
          kind: "study",
          badge: "Study",
          meta: sa.activity_date || "",
          text: sa.summary || sa.subject || "Study activity",
        });
      });
    }
    const emptyMsgs = {
      all: "No activity recorded yet. Start a chat, run an automation, or log a study session.",
      chat: "No chat messages in this session yet. Open AI Chat or Voice Assistant to start.",
      automation: "No automation executions logged yet.",
      study: "No study activity recorded yet.",
    };
    fillDashList(
      el.dashConvsList,
      items.slice(0, 6),
      emptyMsgs[filter] || emptyMsgs.all,
      (it) => {
        const li = document.createElement("li");
        li.className = "dash-conv-item";
        const top = document.createElement("div");
        top.className = "dash-list-top";
        const b = document.createElement("span");
        b.className = `activity-badge ${it.kind}`;
        b.textContent = it.badge;
        const m = document.createElement("span");
        m.className = "dash-conv-meta";
        m.textContent = it.meta;
        top.append(b, m);
        const txt = document.createElement("span");
        txt.textContent = it.text;
        li.append(top, txt);
        return li;
      }
    );
  }

  if (el.dashActivityTabs) {
    el.dashActivityTabs.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-act-filter]");
      if (!btn) return;
      state.activeActivityFilter = btn.dataset.actFilter;
      el.dashActivityTabs.querySelectorAll("[data-act-filter]").forEach((b) => {
        b.classList.toggle("active", b === btn);
      });
      renderRecentActivityFeed();
    });
  }

  // Quick Action Drawer (Task / Note / Reminder)
  function openQuickDrawer(kind) {
    state.quickActionType = kind;
    el.dashQuickMeta.textContent = "";
    el.dashQuickInput.value = "";
    el.dashQuickWhen.value = "";
    const cfg = {
      task: { title: "Quick Task", ph: "Task title (e.g., Review SQL joins)", whenPh: "Due date (optional YYYY-MM-DD)", opts: ["high", "medium", "low"] },
      note: { title: "Quick Note", ph: "Note content…", whenPh: "Note title (optional)", opts: ["General", "Study", "Work", "Project", "Personal", "Important"] },
      reminder: { title: "Quick Reminder", ph: "Remind me to…", whenPh: "YYYY-MM-DD HH:MM (required)", opts: ["none", "daily", "weekly"] },
    }[kind];
    if (!cfg) return;
    el.dashQuickTitle.textContent = cfg.title;
    el.dashQuickInput.placeholder = cfg.ph;
    el.dashQuickWhen.placeholder = cfg.whenPh;
    cfg.opts.forEach((o) => {
      const opt = document.createElement("option"); opt.value = o; opt.textContent = o;
      if (o === "medium") opt.selected = true;
      el.dashQuickMeta.appendChild(opt);
    });
    el.dashQuickDrawer.hidden = false;
    el.dashQuickInput.focus();
  }

  document.querySelectorAll("[data-quick-open]").forEach((btn) => {
    btn.addEventListener("click", () => openQuickDrawer(btn.dataset.quickOpen));
  });
  el.dashQuickClose.addEventListener("click", () => { el.dashQuickDrawer.hidden = true; });
  el.dashQuickForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const val = el.dashQuickInput.value.trim();
    const meta = el.dashQuickMeta.value;
    const when = el.dashQuickWhen.value.trim();
    if (!val) return;
    let url = "/api/tasks";
    let body = { title: val, priority: meta, due_date: when || null };
    if (state.quickActionType === "note") {
      url = "/api/notes";
      body = { title: when || val.slice(0, 40), content: val, category: meta };
    } else if (state.quickActionType === "reminder") {
      url = "/api/reminders";
      if (!when) {
        el.dashFeedback.textContent = "Please provide reminder date & time (YYYY-MM-DD HH:MM).";
        el.dashFeedback.classList.add("error");
        el.dashFeedback.hidden = false;
        return;
      }
      body = { message: val, due_at: when, recurrence: meta };
    }
    const r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) {
      el.dashFeedback.textContent = d.detail || "Could not save quick item.";
      el.dashFeedback.classList.add("error");
      el.dashFeedback.hidden = false;
      return;
    }
    el.dashFeedback.textContent = `Saved ${state.quickActionType}: "${val}"`;
    el.dashFeedback.classList.remove("error");
    el.dashFeedback.hidden = false;
    el.dashQuickDrawer.hidden = true;
    loadDashboard();
    refreshStatus();
  });

  // Global Search
  let searchTimer = null;
  el.globalSearchInput.addEventListener("input", () => {
    clearTimeout(searchTimer);
    const q = el.globalSearchInput.value.trim();
    if (q.length < 2) { el.globalSearchResults.hidden = true; return; }
    searchTimer = setTimeout(async () => {
      try {
        const res = await fetch(`/api/search/global?q=${encodeURIComponent(q)}`);
        const data = await res.json();
        el.globalSearchResults.textContent = "";
        if (!data.results || !data.results.length) {
          const emp = document.createElement("div");
          emp.className = "search-empty";
          emp.textContent = `No matches for "${q}"`;
          el.globalSearchResults.appendChild(emp);
        } else {
          data.results.forEach((hit) => {
            const btn = document.createElement("button");
            btn.type = "button";
            btn.className = "search-hit";
            const top = document.createElement("div");
            top.className = "search-hit-top";
            const b = document.createElement("span");
            b.className = "memory-cat-badge";
            b.textContent = hit.module;
            const ttl = document.createElement("span");
            ttl.textContent = hit.title;
            top.append(b, ttl);
            const sub = document.createElement("span");
            sub.className = "search-hit-sub";
            sub.textContent = hit.subtitle;
            btn.append(top, sub);
            btn.addEventListener("click", () => {
              el.globalSearchResults.hidden = true;
              el.globalSearchInput.value = "";
              switchView(hit.view);
            });
            el.globalSearchResults.appendChild(btn);
          });
        }
        el.globalSearchResults.hidden = false;
      } catch {
        el.globalSearchResults.hidden = true;
      }
    }, 220);
  });
  document.addEventListener("click", (e) => {
    if (!e.target.closest(".global-search-wrap")) {
      el.globalSearchResults.hidden = true;
    }
  });
  document.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.shiftKey && e.key.toLowerCase() === "k") {
      e.preventDefault();
      el.globalSearchInput.focus();
    }
  });

  // Dedicated Voice View controls
  el.voiceBigMicBtn.addEventListener("click", () => {
    triggerVoiceListen();
  });
  el.voiceFallbackForm.addEventListener("submit", (e) => {
    e.preventDefault();
    const txt = el.voiceFallbackInput.value.trim();
    if (!txt) return;
    el.voiceFallbackInput.value = "";
    sendMessage(txt, { source: "text", speakReply: state.ttsEnabled });
  });

  // Theme & App Preference Controls
  el.themeToggleBtn.addEventListener("click", () => {
    applyTheme(state.theme === "dark" ? "light" : "dark");
  });
  el.setTheme.addEventListener("change", () => applyTheme(el.setTheme.value));
  el.setStartView.addEventListener("change", () => {
    state.startView = el.setStartView.value;
    try { localStorage.setItem("manii_start_view", state.startView); } catch { /* ignore */ }
  });
  el.setNotifEnabled.addEventListener("change", () => {
    state.notificationsEnabled = el.setNotifEnabled.checked;
    try { localStorage.setItem("manii_notifs_enabled", state.notificationsEnabled ? "1" : "0"); } catch { /* ignore */ }
  });
  el.setWebDefault.addEventListener("change", () => {
    state.webSearchEnabled = el.setWebDefault.checked;
    updateWebSearchUI();
    try { localStorage.setItem("manii_web_search_v2", state.webSearchEnabled ? "1" : "0"); } catch { /* ignore */ }
  });

  /* ---------- Init ---------- */
  try {
    if (localStorage.getItem("manii_sidebar_collapsed") === "1") {
      el.appShell.classList.add("sidebar-collapsed");
      el.collapseBtn.setAttribute("aria-expanded", "false");
      el.collapseBtn.title = "Expand sidebar";
    }
    const savedWeb = localStorage.getItem("manii_web_search_v2");
    state.webSearchEnabled = savedWeb !== "0";
    if (el.setWebDefault) el.setWebDefault.checked = state.webSearchEnabled;

    const savedTheme = localStorage.getItem("manii_theme");
    applyTheme(savedTheme === "light" ? "light" : "dark");

    const savedNotifs = localStorage.getItem("manii_notifs_enabled");
    state.notificationsEnabled = savedNotifs !== "0";
    if (el.setNotifEnabled) el.setNotifEnabled.checked = state.notificationsEnabled;

    const savedStart = localStorage.getItem("manii_start_view");
    if (savedStart && VIEW_META[savedStart]) {
      state.startView = savedStart;
    }
    if (el.setStartView) el.setStartView.value = state.startView;
  } catch {
    /* ignore storage errors */
  }
  updateWebSearchUI();
  updateBrowserVoiceStatus();
  watchMicPermission();
  updateDashClock();
  setInterval(updateDashClock, 1000);
  switchView(state.startView || "home");
  refreshStatus();
  setInterval(() => {
    if (!state.busy && !state.listening) {
      refreshStatus();
    }
  }, 30000);
  setInterval(pollDueReminders, 20000);
  setInterval(pollAutomationNotifications, 20000);
})();
