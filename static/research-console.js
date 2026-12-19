"use strict";

const API = "/api/v1";
const SAFE_ID = /^CFP_[0-9a-f]{32}$/;
const SAFE_USER_ID = /^USR_[A-Fa-f0-9]{10}$/;
const ANTIGENS = ["CD19", "CD20", "BCMA", "HER2", "EGFR", "PD-L1", "MUC1", "CEA"];
const ROLE_LEVEL = { viewer: 1, clinician: 2, scientist: 3, admin: 4 };

let authToken = null;
let humanChallengeId = null;
let currentUser = null;
let adminUsers = [];

const byId = (id) => document.getElementById(id);
const out = byId("out");

function setVisible(id, visible) {
  const element = byId(id);
  if (element) element.hidden = !visible;
}

function setText(id, value) {
  const element = byId(id);
  if (element) element.textContent = value == null ? "" : String(value);
}

function show(value, summary) {
  const formatted = typeof value === "string" ? value : JSON.stringify(value, null, 2);
  if (out) out.textContent = formatted || "";
  if (currentUser) {
    setVisible("operationStatusPanel", true);
    setText(
      "operationStatus",
      summary || (typeof value === "string" ? value : "عملیات تکمیل شد؛ جزئیات در خروجی پژوهشی نمایش داده شده است.")
    );
  }
}

function showMessage(message) {
  if (currentUser) {
    setVisible("operationStatusPanel", true);
    setText("operationStatus", message);
  } else {
    setText("authMessage", message);
  }
  if (out) out.textContent = message;
}

function validPatientId(value) {
  return SAFE_ID.test(value);
}

function validUserId(value) {
  return SAFE_USER_ID.test(value);
}

function createPseudonymousPatientId() {
  if (!window.crypto || typeof window.crypto.getRandomValues !== "function") {
    throw new Error("مرورگر مولد تصادفی امن را پشتیبانی نمی‌کند؛ ثبت پروفایل متوقف شد.");
  }
  const bytes = new Uint8Array(16);
  window.crypto.getRandomValues(bytes);
  return "CFP_" + Array.from(bytes, (value) => value.toString(16).padStart(2, "0")).join("");
}

function clearSession() {
  authToken = null;
  humanChallengeId = null;
  if (byId("loginChallengeAnswer")) byId("loginChallengeAnswer").value = "";
  currentUser = null;
  adminUsers = [];
  if (byId("grantUserId")) byId("grantUserId").textContent = "";
  if (byId("revokeUserId")) byId("revokeUserId").textContent = "";
  setText("loginPassword", "");
  if (byId("loginPassword")) byId("loginPassword").value = "";
  if (byId("newUserPassword")) byId("newUserPassword").value = "";
  if (byId("patientId")) byId("patientId").value = "";
  if (byId("planPatient")) byId("planPatient").value = "";
  setText("authMessage", "");
  if (byId("readProfileId")) byId("readProfileId").value = "";
  if (byId("profileReadOutput")) byId("profileReadOutput").textContent = "پروفایلی بارگذاری نشده است.";
  setText("sessionSummary", "ورود انجام نشده است.");
  setText("sessionName", "—");
  setText("sessionRole", "—");
  setText("accessNotice", "");
  setText("operationStatus", "");
  [
    "sessionPanel",
    "operationStatusPanel",
    "profileReadPanel",
    "environmentPanel",
    "profilePanel",
    "planPanel",
    "outputPanel",
    "adminPanel"
  ].forEach((id) => setVisible(id, false));
  setVisible("loginPanel", true);
  if (out) out.textContent = "برای استفاده از کنسول پژوهشی وارد حساب مجاز شوید.";
}

class ApiRequestError extends Error {
  constructor(message, status, payload) {
    super(message);
    this.name = "ApiRequestError";
    this.status = status;
    this.payload = payload;
  }
}

async function requestJson(path, options = {}) {
  const { publicRequest = false, ...fetchOptions } = options;
  const headers = {
    Accept: "application/json",
    ...(fetchOptions.headers || {})
  };
  if (fetchOptions.body != null && !headers["Content-Type"]) {
    headers["Content-Type"] = "application/json";
  }
  if (authToken && !publicRequest) {
    headers.Authorization = "Bearer " + authToken;
  }

  let response;
  try {
    response = await fetch(API + path, {
      ...fetchOptions,
      headers,
      cache: "no-store",
      credentials: "same-origin"
    });
  } catch (error) {
    throw new ApiRequestError(
      "ارتباط با سرور برقرار نشد. وضعیت API، شبکه و آدرس میزبان را بررسی کنید.",
      0,
      null
    );
  }

  const raw = await response.text();
  let payload = null;
  if (raw) {
    try {
      payload = JSON.parse(raw);
    } catch (error) {
      payload = { detail: "پاسخ سرور JSON معتبر نبود." };
    }
  }

  if (response.status === 401 && authToken && !publicRequest) {
    clearSession();
    refreshHumanChallenge();
  }

  if (!response.ok) {
    const detailValue = payload?.detail;
    const detail = typeof detailValue === "string"
      ? detailValue
      : Array.isArray(detailValue)
        ? detailValue.map((item) => {
            const location = Array.isArray(item?.loc) ? item.loc.join(".") : "";
            const message = typeof item?.msg === "string" ? item.msg : "ورودی نامعتبر است";
            return location ? location + ": " + message : message;
          }).join("; ")
        : "درخواست انجام نشد.";
    throw new ApiRequestError("HTTP " + response.status + " — " + detail, response.status, payload);
  }
  return payload;
}

async function refreshHumanChallenge() {
  humanChallengeId = null;
  const question = byId("loginChallengeQuestion");
  const answer = byId("loginChallengeAnswer");
  const refresh = byId("refreshLoginChallenge");
  if (answer) answer.value = "";
  if (question) question.textContent = "در حال دریافت پرسش تأیید انسان...";
  if (refresh) refresh.disabled = true;
  try {
    const challenge = await requestJson("/auth/challenge", {
      method: "GET",
      publicRequest: true
    });
    if (
      !challenge ||
      typeof challenge.challenge_id !== "string" ||
      !/^[A-Za-z0-9_-]{20,64}$/.test(challenge.challenge_id) ||
      typeof challenge.question !== "string"
    ) {
      throw new Error("پاسخ چالش امنیتی معتبر نیست.");
    }
    humanChallengeId = challenge.challenge_id;
    setText("loginChallengeQuestion", challenge.question);
    setText(
      "loginChallengeStatus",
      "پرسش تا " + challenge.expires_in + " ثانیه معتبر است و پس از یک پاسخ موفق مصرف می‌شود."
    );
  } catch (error) {
    setText("loginChallengeQuestion", "دریافت پرسش امنیتی انجام نشد.");
    setText("loginChallengeStatus", "اتصال به سرویس تأیید انسان برقرار نشد؛ ورود تا دریافت پرسش معتبر امکان‌پذیر نیست.");
  } finally {
    if (refresh) refresh.disabled = false;
  }
}

async function withBusy(button, operation) {
  if (!button) return;
  button.disabled = true;
  const previous = button.textContent;
  button.textContent = "در حال اجرا…";
  try {
    await operation();
  } catch (error) {
    showMessage("خطا: " + (error instanceof Error ? error.message : "خطای نامشخص"));
  } finally {
    button.disabled = false;
    button.textContent = previous;
  }
}

async function loadGovernance() {
  try {
    const data = await requestJson("/ml/governance", {
      method: "GET",
      publicRequest: true
    });
    setText(
      "governanceNotice",
      data.notice ||
      "فقط پژوهشی: اعتبار زیستی و بالینی مدل v2 اثبات نشده است؛ استفاده برای تصمیم درمانی مجاز نیست."
    );
  } catch (error) {
    setText(
      "governanceNotice",
      "فقط پژوهشی: وضعیت حاکمیت مدل از سرور دریافت نشد؛ خروجی برای تصمیم درمانی استفاده نشود."
    );
  }
}

function formatHealth(health) {
  const services = health && health.services ? health.services : {};
  return "وضعیت API: " + (health?.status || "نامشخص") +
    " | پایگاه داده: " + (services.database || "نامشخص") +
    " | مدل: " + (services.response_model || "نامشخص") +
    " | ذخیره‌سازی: " + (services.object_storage || "نامشخص");
}

async function loadEnvironmentSummary(canUseResearch) {
  try {
    const health = await requestJson("/health/ready", {
      method: "GET",
      publicRequest: true
    });
    setText("apiStatus", formatHealth(health));
  } catch (error) {
    const healthPayload = error instanceof ApiRequestError ? error.payload : null;
    if (healthPayload && healthPayload.services) {
      setText("apiStatus", formatHealth(healthPayload) + " (پاسخ آمادگی با خطا همراه بود)");
    } else {
      setText("apiStatus", "وضعیت API در دسترس نیست: " + error.message);
    }
  }

  if (!canUseResearch) {
    setText("registryStatus", "نمایش رجیستری مدل برای نقش clinician مجاز نیست.");
    return;
  }

  try {
    const registry = await requestJson("/ml/registry", { method: "GET" });
    const versions = Array.isArray(registry.versions) ? registry.versions : [];
    setText(
      "registryStatus",
      "نسخه تولیدی: " + (registry.production_version || "هیچ نسخه‌ای ثبت نشده است") +
      " | نسخه‌های پژوهشی: " +
      versions.map((item) => item.version || item.name || "نسخه").join(", ")
    );
  } catch (error) {
    setText("registryStatus", "وضعیت ثبت مدل دریافت نشد: " + error.message);
  }
}

function roleCapabilities(user) {
  const level = ROLE_LEVEL[user?.role] || 0;
  return {
    canManageProfiles: level >= ROLE_LEVEL.clinician,
    canUseResearch: level >= ROLE_LEVEL.scientist,
    canAdminister: user?.role === "admin"
  };
}

async function loadAdminUsers() {
  setText("adminUsersStatus", "در حال دریافت فهرست حساب‌ها...");
  try {
    const users = await requestJson("/auth/users", { method: "GET" });
    if (!Array.isArray(users)) {
      throw new Error("ساختار فهرست حساب‌ها معتبر نیست.");
    }

    adminUsers = users;
    const grantSelect = byId("grantUserId");
    const revokeSelect = byId("revokeUserId");
    grantSelect.textContent = "";
    revokeSelect.textContent = "";

    const addOption = (select, value, label, role) => {
      const option = document.createElement("option");
      option.value = value;
      option.textContent = label;
      if (role) option.dataset.role = role;
      select.appendChild(option);
    };
    addOption(grantSelect, "", "انتخاب حساب فعال...");
    addOption(revokeSelect, "", "انتخاب حساب...");

    const activeUsers = users.filter((user) => user.is_active === true && user.user_id !== currentUser?.user_id);
    for (const user of activeUsers) {
      const label = (user.full_name || user.email) + " · " + user.role + " · " + user.user_id;
      addOption(grantSelect, user.user_id, label, user.role);
    }
    for (const user of users) {
      const status = user.is_active ? "فعال" : "غیرفعال";
      const label = (user.full_name || user.email) + " · " + user.role + " · " +
        user.user_id + " · " + status;
      addOption(revokeSelect, user.user_id, label);
    }

    setText(
      "adminUsersStatus",
      "تعداد حساب‌ها: " + users.length + " · فعال: " + activeUsers.length +
      " · حساب‌های غیرفعال فقط در فهرست لغو دسترسی نشان داده می‌شوند."
    );
  } catch (error) {
    setText("adminUsersStatus", "فهرست حساب‌ها دریافت نشد: " + error.message);
  }
}

async function establishSession(token) {
  if (typeof token !== "string" || token.length < 20) {
    throw new Error("پاسخ ورود فاقد access token معتبر است.");
  }
  authToken = token;
  try {
    const user = await requestJson("/auth/me", { method: "GET" });
    if (
      !user ||
      typeof user !== "object" ||
      !ROLE_LEVEL[user.role] ||
      user.is_active !== true ||
      !validUserId(user.user_id) ||
      typeof user.email !== "string"
    ) {
      throw new Error("پاسخ هویت حساب نامعتبر یا غیرفعال است؛ نشست پذیرفته نشد.");
    }
    currentUser = user;
  } catch (error) {
    clearSession();
    throw error;
  }

  const caps = roleCapabilities(currentUser);
  setVisible("loginPanel", false);
  setVisible("sessionPanel", true);
  setVisible("profileReadPanel", true);
  setVisible("environmentPanel", caps.canManageProfiles);
  setVisible("profilePanel", caps.canManageProfiles);
  setVisible("planPanel", caps.canUseResearch);
  setVisible("outputPanel", caps.canUseResearch);
  setVisible("adminPanel", caps.canAdminister);
  setVisible("operationStatusPanel", true);

  setText("sessionName", currentUser.full_name || currentUser.email || "کاربر");
  setText("sessionRole", "نقش: " + currentUser.role + " | شناسه حساب: " + currentUser.user_id);
  setText(
    "sessionSummary",
    (currentUser.full_name || currentUser.email || "کاربر") + " · " + currentUser.role
  );

  let accessMessage;
  if (caps.canAdminister) {
    accessMessage = "مدیر سامانه: امکان ایجاد حساب و مدیریت اعطای/لغو دسترسی وجود دارد. دسترسی هر پروفایل همچنان نیازمند مجوز صریح است.";
  } else if (caps.canUseResearch) {
    accessMessage = "دسترسی پژوهشی فعال است. این حساب فقط به پروفایل‌هایی دسترسی دارد که مجوز صریح read/manage برای آن صادر شده باشد.";
  } else if (caps.canManageProfiles) {
    accessMessage = "دسترسی ثبت پروفایل فعال است. نقش clinician امکان ثبت پروفایل را دارد، اما به رجیستری مدل و گردش کار شبیه‌سازی پژوهشی دسترسی ندارد.";
  } else {
    accessMessage = "این حساب نقش viewer دارد؛ پنل عملیاتی برای آن فعال نیست. مشاهدهٔ پروفایل‌ها فقط از طریق مجوز read صادرشده و API امکان‌پذیر است.";
  }
  setText("accessNotice", accessMessage);
  await loadEnvironmentSummary(caps.canUseResearch);
  if (caps.canAdminister) await loadAdminUsers();
}

byId("readProfileForm").addEventListener("submit", (event) => {
  event.preventDefault();
  const button = byId("readProfileButton");
  const patientId = byId("readProfileId").value.trim();
  if (!validPatientId(patientId)) {
    showMessage("شناسه پروفایل معتبر نیست؛ قالب مجاز CFP_ به همراه ۳۲ رقم هگزادسیمال کوچک است.");
    return;
  }
  withBusy(button, async () => {
    const profile = await requestJson(
      "/patients/" + encodeURIComponent(patientId),
      { method: "GET" }
    );
    byId("profileReadOutput").textContent = JSON.stringify(profile, null, 2);
    showMessage("پروفایل مجاز با موفقیت بارگذاری شد: " + patientId);
  });
});

byId("refreshLoginChallenge").addEventListener("click", () => {
  refreshHumanChallenge();
});

byId("toggleLoginPassword").addEventListener("click", () => {
  const passwordInput = byId("loginPassword");
  const isVisible = passwordInput.type === "text";
  passwordInput.type = isVisible ? "password" : "text";
  byId("toggleLoginPassword").textContent = isVisible ? "نمایش گذرواژه" : "مخفی‌کردن گذرواژه";
  byId("toggleLoginPassword").setAttribute("aria-pressed", String(!isVisible));
});

byId("loginForm").addEventListener("submit", (event) => {
  event.preventDefault();
  const button = byId("loginButton");
  const email = byId("loginEmail").value.trim();
  const password = byId("loginPassword").value;
  const challengeId = humanChallengeId;
  const challengeAnswer = byId("loginChallengeAnswer").value.trim();
  if (!challengeId || !/^[0-9]{1,3}$/.test(challengeAnswer)) {
    showMessage("پرسش تأیید انسان معتبر نیست یا پاسخ عددی کامل نشده است. پرسش تازه دریافت کنید.");
    refreshHumanChallenge();
    return;
  }
  withBusy(button, async () => {
    try {
      const result = await requestJson("/auth/login", {
        method: "POST",
        publicRequest: true,
        headers: {
          "X-Human-Challenge-ID": challengeId,
          "X-Human-Challenge-Answer": challengeAnswer
        },
        body: JSON.stringify({ email, password })
      });
      await establishSession(result?.access_token);
      byId("loginPassword").value = "";
      setText("authMessage", "");
      show("ورود موفق بود. قابلیت‌های نمایش‌داده‌شده بر اساس نقش حساب و مجوزهای سمت سرور تنظیم شده‌اند.");
    } finally {
      if (!currentUser) await refreshHumanChallenge();
      else {
        humanChallengeId = null;
        byId("loginChallengeAnswer").value = "";
      }
    }
  });
});

byId("logoutButton").addEventListener("click", () => {
  withBusy(byId("logoutButton"), async () => {
    let message;
    try {
      await requestJson("/auth/logout", { method: "POST" });
      message = "خروج انجام شد و ابطال سمت سرور تأیید شد.";
    } catch (error) {
      message = "توکن از صفحه پاک شد، اما ابطال سمت سرور تأیید نشد: " + error.message;
    } finally {
      clearSession();
      refreshHumanChallenge();
    }
    setText("authMessage", message);
  });
});

byId("refreshStatusButton").addEventListener("click", () => {
  withBusy(byId("refreshStatusButton"), async () => {
    const caps = roleCapabilities(currentUser);
    await loadEnvironmentSummary(caps.canUseResearch);
    showMessage("وضعیت محیط و مدل به‌روزرسانی شد.");
  });
});

byId("refreshUsersButton").addEventListener("click", () => {
  withBusy(byId("refreshUsersButton"), loadAdminUsers);
});

byId("generatePatientIdButton").addEventListener("click", () => {
  try {
    const patientId = createPseudonymousPatientId();
    byId("patientId").value = patientId;
    if (byId("planPatient")) byId("planPatient").value = patientId;
    showMessage("شناسه مستعار تصادفی تولید شد؛ هیچ مشخصه هویتی در آن وجود ندارد.");
  } catch (error) {
    showMessage(error instanceof Error ? error.message : "تولید شناسه امن ممکن نشد.");
  }
});

byId("registerForm").addEventListener("submit", (event) => {
  event.preventDefault();
  const button = byId("registerButton");
  const patient_id = byId("patientId").value.trim();
  if (!validPatientId(patient_id)) {
    showMessage("شناسه نامعتبر است؛ ابتدا با دکمهٔ تولید شناسه امن یک شناسه CFP_ بسازید.");
    return;
  }

  let antigen_expression;
  let hlaValues;
  try {
    antigen_expression = ANTIGENS.map((antigen) => {
      const field = document.querySelector('[data-antigen="' + antigen + '"]');
      if (!field) throw new Error("فیلد آنتی‌ژن " + antigen + " در رابط پیدا نشد.");
      const value = Number(field.value);
      if (field.value.trim() === "" || !Number.isFinite(value) || value < 0 || value > 100) {
        throw new Error("برای هر هشت آنتی‌ژن باید مقدار اندازه‌گیری‌شده بین صفر تا صد وارد شود.");
      }
      return { antigen, expression_pct: value };
    });
    const hlaA = byId("hla_a");
    const hlaDrb = byId("hla_drb");
    hlaValues = [hlaA, hlaDrb].map((field) => {
      const value = Number(field.value);
      if (field.value.trim() === "" || !Number.isInteger(value) || value < 0 || value > 2) {
        throw new Error("هر دو مقدار HLA باید عدد صحیح بین صفر و دو باشند.");
      }
      return value;
    });
  } catch (error) {
    showMessage(error instanceof Error ? error.message : "ورودی پروفایل نامعتبر است.");
    return;
  }

  const payload = {
    patient_id,
    hla_profile: [
      { allele: "HLA-A*02:01", copies: hlaValues[0] },
      { allele: "HLA-DRB1*01:01", copies: hlaValues[1] }
    ],
    antigen_expression
  };
  withBusy(button, async () => {
    const result = await requestJson("/patients/", {
      method: "POST",
      body: JSON.stringify(payload)
    });
    if (byId("planPatient")) byId("planPatient").value = patient_id;
    show(
      result,
      "پروفایل با موفقیت ثبت شد. شناسه: " + patient_id +
      (roleCapabilities(currentUser).canUseResearch
        ? " — این حساب برای این پروفایل مجوز manage دارد."
        : " — نقش clinician امکان اجرای گردش کار پژوهشی را ندارد.")
    );
  });
});

byId("planForm").addEventListener("submit", (event) => {
  event.preventDefault();
  const button = byId("planButton");
  const patient_id = byId("planPatient").value.trim();
  const target_antigen = byId("targetAntigen").value;
  const car_version = byId("carVersion").value;
  const dose_cells = Number(byId("doseCells").value);
  if (!validPatientId(patient_id)) {
    showMessage("شناسه نامعتبر است؛ ابتدا پروفایل را ثبت کنید یا شناسه مجاز CFP_ را وارد کنید.");
    return;
  }
  if (!Number.isInteger(dose_cells) || dose_cells <= 0 || dose_cells > 1e12) {
    showMessage("پارامتر شبیه‌سازی باید عدد صحیح مثبت و در محدوده مجاز باشد.");
    return;
  }
  withBusy(button, async () => {
    const data = await requestJson("/therapy/plan", {
      method: "POST",
      body: JSON.stringify({ patient_id, target_antigen, car_version, dose_cells })
    });
    show(
      data,
      "سناریوی پژوهشی اجرا شد. توجه: خروجی مدل فقط پژوهشی است و اعتبار بالینی آن اثبات نشده است."
    );
  });
});

byId("provisionUserForm").addEventListener("submit", (event) => {
  event.preventDefault();
  const button = byId("provisionUserButton");
  const payload = {
    full_name: byId("newUserName").value.trim(),
    email: byId("newUserEmail").value.trim(),
    password: byId("newUserPassword").value,
    role: byId("newUserRole").value
  };
  if (payload.password.length < 8 || payload.password.length > 128) {
    showMessage("گذرواژه حساب جدید باید بین ۸ تا ۱۲۸ نویسه باشد.");
    return;
  }
  if (!["viewer", "clinician", "scientist"].includes(payload.role)) {
    showMessage("این فرم فقط می‌تواند حساب viewer، clinician یا scientist بسازد.");
    return;
  }
  withBusy(button, async () => {
    try {
      const user = await requestJson("/auth/register", {
        method: "POST",
        body: JSON.stringify(payload)
      });
      await loadAdminUsers();
      show(
        user,
        "حساب ایجاد شد: " + user.user_id + " · نقش: " + user.role +
        " · ایمیل: " + user.email
      );
    } finally {
      byId("newUserPassword").value = "";
    }
  });
});

byId("grantAccessForm").addEventListener("submit", (event) => {
  event.preventDefault();
  const button = byId("grantAccessButton");
  const patientId = byId("grantPatientId").value.trim();
  const userId = byId("grantUserId").value.trim();
  const permission = byId("grantPermission").value;
  if (!validPatientId(patientId) || !validUserId(userId)) {
    showMessage("شناسه پروفایل یا حساب کاربری معتبر نیست.");
    return;
  }
  const targetUser = adminUsers.find((user) => user.user_id === userId && user.is_active === true);
  if (!targetUser) {
    showMessage("حساب انتخاب‌شده فعال نیست یا فهرست حساب‌ها به‌روز نیست.");
    return;
  }
  if (permission === "manage" && !["scientist", "admin"].includes(targetUser.role)) {
    showMessage("مجوز manage فقط برای حساب‌های scientist یا admin قابل اعطا است؛ برای نقش‌های دیگر از read استفاده کنید.");
    return;
  }
  withBusy(button, async () => {
    const result = await requestJson(
      "/patients/" + encodeURIComponent(patientId) + "/access",
      {
        method: "POST",
        body: JSON.stringify({ user_id: userId, permission })
      }
    );
    show(
      result,
      "دسترسی " + permission + " برای حساب " + userId +
      " روی پروفایل " + patientId + " ثبت شد."
    );
  });
});

byId("revokeAccessForm").addEventListener("submit", (event) => {
  event.preventDefault();
  const button = byId("revokeAccessButton");
  const patientId = byId("revokePatientId").value.trim();
  const userId = byId("revokeUserId").value.trim();
  if (!validPatientId(patientId) || !validUserId(userId)) {
    showMessage("شناسه پروفایل یا حساب کاربری معتبر نیست.");
    return;
  }
  if (!window.confirm("دسترسی فعال این حساب به این پروفایل لغو شود؟ این عملیات قابل بازگشت از طریق اعطای مجدد دسترسی است.")) {
    return;
  }
  withBusy(button, async () => {
    await requestJson(
      "/patients/" + encodeURIComponent(patientId) + "/access/" + encodeURIComponent(userId),
      { method: "DELETE" }
    );
    showMessage("دسترسی حساب " + userId + " به پروفایل " + patientId + " لغو شد.");
  });
});

clearSession();
loadGovernance();
refreshHumanChallenge();
