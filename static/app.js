"use strict";

const API = "/api/v1";
let accessToken = null;
let activeUser = null;

const elements = {
  loginEmail: document.getElementById("loginEmail"),
  loginPassword: document.getElementById("loginPassword"),
  loginButton: document.getElementById("loginButton"),
  logoutButton: document.getElementById("logoutButton"),
  authStatus: document.getElementById("authStatus"),
  patientId: document.getElementById("patientId"),
  antigen: document.getElementById("antigen"),
  expression: document.getElementById("expr"),
  planPatient: document.getElementById("planPatient"),
  registerPatientButton: document.getElementById("registerPatientButton"),
  runPlanButton: document.getElementById("runPlanButton"),
  output: document.getElementById("out")
};

function show(data) {
  elements.output.textContent =
    typeof data === "string" ? data : JSON.stringify(data, null, 2);
}

function updateAuthStatus(message) {
  elements.authStatus.textContent = message;
}

function setAuthenticatedState(authenticated) {
  elements.registerPatientButton.disabled = !authenticated;
  elements.runPlanButton.disabled = !authenticated;
  elements.patientId.disabled = !authenticated;
  elements.antigen.disabled = !authenticated;
  elements.expression.disabled = !authenticated;
  elements.planPatient.disabled = !authenticated;
  elements.logoutButton.disabled = !authenticated;
}

function logout() {
  accessToken = null;
  activeUser = null;
  setAuthenticatedState(false);
  elements.loginPassword.value = "";
  updateAuthStatus("از سامانه خارج شدید. برای ادامه دوباره وارد شوید.");
}

function authHeaders(extraHeaders = {}) {
  const headers = { ...extraHeaders };
  if (accessToken) headers.Authorization = "Bearer " + accessToken;
  return headers;
}

async function apiRequest(path, options = {}) {
  const response = await fetch(API + path, {
    ...options,
    headers: authHeaders(options.headers || {})
  });
  const data = await response.json().catch(() => ({ detail: "پاسخ نامعتبر از سرور" }));
  if (response.status === 401) {
    logout();
    throw new Error("نشست معتبر نیست یا منقضی شده است؛ دوباره وارد شوید.");
  }
  if (!response.ok) {
    throw new Error(data.detail || ("خطای سرور: " + response.status));
  }
  return data;
}

async function login() {
  const email = elements.loginEmail.value.trim();
  const password = elements.loginPassword.value;
  if (!email || !password) {
    updateAuthStatus("ایمیل و رمز عبور را وارد کنید.");
    return;
  }
  elements.loginButton.disabled = true;
  try {
    const response = await fetch(API + "/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email, password })
    });
    const data = await response.json().catch(() => ({ detail: "پاسخ نامعتبر از سرور" }));
    if (!response.ok) throw new Error(data.detail || "ورود ناموفق بود.");
    accessToken = data.access_token;
    activeUser = await apiRequest("/auth/me");
    setAuthenticatedState(true);
    updateAuthStatus("وارد شدید: " + activeUser.email + " — نقش: " + activeUser.role);
    elements.loginPassword.value = "";
    show("ورود موفق بود. نشست فقط در حافظه همین صفحه نگهداری می‌شود.");
  } catch (error) {
    logout();
    updateAuthStatus(error.message);
  } finally {
    elements.loginButton.disabled = false;
  }
}

async function registerPatient() {
  try {
    const patient_id = elements.patientId.value.trim();
    const antigen = elements.antigen.value.trim();
    const expression_pct = Number(elements.expression.value);
    const data = await apiRequest("/patients/", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        patient_id,
        hla_profile: [{ allele: "HLA-A*02:01", copies: 1 }],
        antigen_expression: [{ antigen, expression_pct }]
      })
    });
    show(data);
  } catch (error) {
    show(error.message);
  }
}

async function runPlan() {
  try {
    const patient_id = elements.planPatient.value.trim();
    const data = await apiRequest("/therapy/plan", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ patient_id, dose_cells: 1e8 })
    });
    if (data.simulation && data.simulation.clinical_narrative) {
      show(data.simulation.clinical_narrative + "\n\n" + JSON.stringify(data, null, 2));
    } else {
      show(data);
    }
  } catch (error) {
    show(error.message);
  }
}

// Keep all patient/therapy controls inactive until the server confirms the current token.
setAuthenticatedState(false);

elements.loginButton.addEventListener("click", login);
elements.logoutButton.addEventListener("click", logout);
elements.registerPatientButton.addEventListener("click", registerPatient);
elements.runPlanButton.addEventListener("click", runPlan);
