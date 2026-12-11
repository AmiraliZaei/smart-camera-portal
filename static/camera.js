const acceptTerms = document.getElementById("acceptTerms");
const enableCameraBtn = document.getElementById("enableCameraBtn");
const captureSendBtn = document.getElementById("captureSendBtn");
const video = document.getElementById("video");
const placeholder = document.getElementById("placeholder");
const statusBox = document.getElementById("status");

let stream = null;

function showStatus(message, isError = false) {
  statusBox.textContent = message;
  statusBox.classList.toggle("error", isError);
}

acceptTerms.addEventListener("change", () => {
  enableCameraBtn.disabled = !acceptTerms.checked;
});

enableCameraBtn.addEventListener("click", async () => {
  if (!acceptTerms.checked) return;
  enableCameraBtn.disabled = true;
  showStatus("Requesting camera permission...");
  try {
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      throw new Error("Camera access requires HTTPS and a supported browser.");
    }
    if (stream) stream.getTracks().forEach(track => track.stop());
    stream = await navigator.mediaDevices.getUserMedia({
      audio: false,
      video: { facingMode: { ideal: "user" }, width: { ideal: 1280 }, height: { ideal: 720 } }
    });
    video.srcObject = stream;
    await video.play();
    video.hidden = false;
    placeholder.hidden = true;
    captureSendBtn.hidden = false;
    captureSendBtn.disabled = false;
    showStatus("Camera is ready. Press Capture & Send Photo when you are ready.");
  } catch (error) {
    showStatus(error.message || "Camera permission was not granted. Check your browser settings.", true);
    enableCameraBtn.disabled = false;
  }
});

captureSendBtn.addEventListener("click", async () => {
  if (!stream || !video.videoWidth) {
    showStatus("Please enable the camera first.", true);
    return;
  }

  captureSendBtn.disabled = true;
  showStatus("Capturing and uploading your photo...");

  const canvas = document.createElement("canvas");
  canvas.width = video.videoWidth;
  canvas.height = video.videoHeight;
  canvas.getContext("2d").drawImage(video, 0, 0, canvas.width, canvas.height);

  canvas.toBlob(async (blob) => {
    if (!blob) {
      showStatus("Could not capture the photo. Please try again.", true);
      captureSendBtn.disabled = false;
      return;
    }

    const formData = new FormData();
    formData.append("photo", blob, "camera.jpg");

    try {
      const response = await fetch("/upload", { method: "POST", body: formData });
      const result = await response.json();
      if (!response.ok || !result.ok) throw new Error(result.error || "Upload failed.");

      showStatus("Your photo has been uploaded successfully.");
      if (stream) stream.getTracks().forEach(track => track.stop());
      stream = null;
      video.srcObject = null;
      video.hidden = true;
      placeholder.hidden = false;
      placeholder.textContent = "Your photo has been sent.";
      captureSendBtn.hidden = true;
      enableCameraBtn.disabled = false;
      enableCameraBtn.textContent = "Enable Camera Again";
    } catch (error) {
      showStatus(error.message || "Upload failed. Please try again.", true);
      captureSendBtn.disabled = false;
    }
  }, "image/jpeg", 0.9);
});

window.addEventListener("pagehide", () => {
  if (stream) stream.getTracks().forEach(track => track.stop());
});
