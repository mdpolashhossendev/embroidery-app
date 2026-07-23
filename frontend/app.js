// Change this to your deployed backend URL, or leave as-is for local dev.
let API_URL = localStorage.getItem("EMB_API_URL") || "http://localhost:8000";

const $ = (id) => document.getElementById(id);

const state = { file: null, mode: "logo" };

function refreshApiLabel() {
  $("apiUrlLabel").textContent = API_URL;
}
refreshApiLabel();

$("changeApiUrl").addEventListener("click", (e) => {
  e.preventDefault();
  const v = prompt("ব্যাকএন্ড API URL দিন:", API_URL);
  if (v) {
    API_URL = v.replace(/\/$/, "");
    localStorage.setItem("EMB_API_URL", API_URL);
    refreshApiLabel();
  }
});

// ---- file selection ----
const dropzone = $("dropzone");
const fileInput = $("fileInput");

dropzone.addEventListener("click", () => fileInput.click());
["dragover", "dragenter"].forEach((ev) =>
  dropzone.addEventListener(ev, (e) => { e.preventDefault(); dropzone.classList.add("dragover"); })
);
["dragleave", "drop"].forEach((ev) =>
  dropzone.addEventListener(ev, (e) => { e.preventDefault(); dropzone.classList.remove("dragover"); })
);
dropzone.addEventListener("drop", (e) => {
  if (e.dataTransfer.files.length) handleFile(e.dataTransfer.files[0]);
});
fileInput.addEventListener("change", (e) => {
  if (e.target.files.length) handleFile(e.target.files[0]);
});

function handleFile(file) {
  if (!file.type.startsWith("image/")) {
    setStatus("দয়া করে একটি ইমেজ ফাইল বেছে নিন", true);
    return;
  }
  state.file = file;
  const url = URL.createObjectURL(file);
  $("sourcePreview").src = url;
  $("sourcePreview").classList.remove("hidden");
  $("dropText").classList.add("hidden");
  $("convertBtn").disabled = false;
  setStatus("");
}

// ---- mode toggle ----
document.querySelectorAll(".seg-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".seg-btn").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    state.mode = btn.dataset.mode;
  });
});

// ---- sliders ----
const bind = (rangeId, labelId) => {
  const r = $(rangeId), l = $(labelId);
  r.addEventListener("input", () => (l.textContent = r.value));
};
bind("widthRange", "widthVal");
bind("colorsRange", "colorsVal");
bind("densityRange", "densityVal");
bind("angleRange", "angleVal");

function setStatus(msg, isError = false) {
  const el = $("statusMsg");
  el.textContent = msg;
  el.style.color = isError ? "#ff6b6b" : "#9aa2b1";
}

// ---- convert ----
$("convertBtn").addEventListener("click", async () => {
  if (!state.file) return;
  const btn = $("convertBtn");
  btn.disabled = true;
  setStatus("AI দিয়ে ডিজিটাইজ করা হচ্ছে... এক মুহূর্ত অপেক্ষা করুন");

  const fd = new FormData();
  fd.append("file", state.file);
  fd.append("mode", state.mode);
  fd.append("format", $("formatSelect").value);
  fd.append("width_mm", $("widthRange").value);
  fd.append("n_colors", $("colorsRange").value);
  fd.append("density_mm", $("densityRange").value);
  fd.append("angle_deg", $("angleRange").value);

  try {
    const res = await fetch(`${API_URL}/api/convert`, { method: "POST", body: fd });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "কনভার্সন ব্যর্থ হয়েছে");

    $("stitchPreview").src = `data:image/png;base64,${data.preview_base64}`;
    $("stitchPreview").classList.remove("hidden");
    $("previewPlaceholder").classList.add("hidden");

    $("stitchCount").textContent = data.stitch_count.toLocaleString();
    $("colorCount").textContent = data.color_count;
    const sw = $("swatches");
    sw.innerHTML = "";
    data.colors_hex.forEach((c) => {
      const span = document.createElement("span");
      span.style.background = c;
      sw.appendChild(span);
    });
    $("resultInfo").classList.remove("hidden");

    const dl = $("downloadBtn");
    dl.href = `data:application/octet-stream;base64,${data.file_base64}`;
    dl.download = data.filename;
    dl.classList.remove("hidden");

    setStatus(`✅ সম্পন্ন — ${data.stitch_count.toLocaleString()} স্টিচ, ${data.color_count} রঙ`);
  } catch (err) {
    setStatus(`❌ ${err.message}`, true);
  } finally {
    btn.disabled = false;
  }
});
