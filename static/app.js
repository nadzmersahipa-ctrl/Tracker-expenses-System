const palette = ["#743bd0", "#ef795f", "#f1bd4f", "#36a69a", "#7886df", "#ec9a52", "#b36acb"];

function prepareCanvas(canvas) {
  const bounds = canvas.getBoundingClientRect();
  const ratio = window.devicePixelRatio || 1;
  canvas.width = Math.max(1, Math.round(bounds.width * ratio));
  canvas.height = Math.max(1, Math.round(bounds.height * ratio));
  const context = canvas.getContext("2d");
  context.scale(ratio, ratio);
  return { context, width: bounds.width, height: bounds.height };
}

function drawSpendingChart() {
  const canvas = document.getElementById("spending-chart");
  const legend = document.getElementById("chart-legend");
  if (!canvas || !legend) return;
  const labels = JSON.parse(legend.dataset.labels || "[]");
  const values = JSON.parse(legend.dataset.values || "[]").map(Number);
  const { context, width, height } = prepareCanvas(canvas);
  const total = values.reduce((sum, value) => sum + value, 0);
  const centerX = width / 2;
  const centerY = height / 2;
  const radius = Math.min(width, height) * .43;
  let angle = -Math.PI / 2;
  values.forEach((value, index) => {
    const next = angle + (value / total) * Math.PI * 2;
    context.beginPath();
    context.arc(centerX, centerY, radius, angle, next);
    context.strokeStyle = palette[index % palette.length];
    context.lineWidth = Math.max(15, radius * .25);
    context.lineCap = "butt";
    context.stroke();
    angle = next;
  });
  context.textAlign = "center";
  context.fillStyle = "#251b38";
  context.font = "700 17px 'Plus Jakarta Sans', sans-serif";
  context.fillText(`₱${total.toLocaleString("en-PH", { maximumFractionDigits: 0 })}`, centerX, centerY + 2);
  context.fillStyle = "#82788f";
  context.font = "10px 'Nunito Sans', sans-serif";
  context.fillText("spent", centerX, centerY + 19);
  legend.innerHTML = labels.map((label, index) => `<div class="legend-item"><i class="legend-swatch" style="background:${palette[index % palette.length]}"></i><span>${escapeHtml(label)}</span><strong>₱${values[index].toLocaleString("en-PH", { maximumFractionDigits: 0 })}</strong></div>`).join("");
}

function drawReportChart() {
  const canvas = document.getElementById("report-chart");
  if (!canvas) return;
  const income = JSON.parse(canvas.dataset.income || "[]").map(Number);
  const expenses = JSON.parse(canvas.dataset.expenses || "[]").map(Number);
  const { context, width, height } = prepareCanvas(canvas);
  const left = 37;
  const right = 8;
  const top = 14;
  const bottom = 10;
  const plotWidth = width - left - right;
  const plotHeight = height - top - bottom;
  const maxValue = Math.max(...income, ...expenses, 1);
  const gridCount = 4;
  context.font = "10px 'Nunito Sans', sans-serif";
  context.textAlign = "right";
  for (let index = 0; index <= gridCount; index += 1) {
    const y = top + (plotHeight / gridCount) * index;
    const value = maxValue * (1 - index / gridCount);
    context.beginPath();
    context.moveTo(left, y);
    context.lineTo(width - right, y);
    context.strokeStyle = "#eee9f5";
    context.stroke();
    context.fillStyle = "#8e849a";
    context.fillText(value >= 1000 ? `${(value / 1000).toFixed(value >= 10000 ? 0 : 1)}k` : Math.round(value), left - 7, y + 3);
  }
  const groupWidth = plotWidth / 12;
  const barWidth = Math.max(3, Math.min(12, groupWidth * .27));
  for (let index = 0; index < 12; index += 1) {
    const center = left + groupWidth * (index + .5);
    [[income[index] || 0, "#743bd0", -barWidth * .58], [expenses[index] || 0, "#ef795f", barWidth * .58]].forEach(([value, color, shift]) => {
      const barHeight = (value / maxValue) * plotHeight;
      context.fillStyle = color;
      context.beginPath();
      context.roundRect(center + shift - barWidth / 2, top + plotHeight - barHeight, barWidth, barHeight, [3, 3, 0, 0]);
      context.fill();
    });
  }
}

function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, (character) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[character]);
}

const assistantForm = document.getElementById("assistant-form");
let answerAudio;
if (assistantForm) {
  assistantForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const output = document.getElementById("assistant-output");
    const question = document.getElementById("assistant-question");
    const voiceButton = document.getElementById("voice-button");
    const submit = assistantForm.querySelector("button[type=submit]");
    submit.disabled = true;
    voiceButton.hidden = true;
    output.textContent = "Thinking…";
    try {
      const response = await fetch("/api/assistant", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRFToken": document.querySelector('meta[name="csrf-token"]').content },
        body: JSON.stringify({ question: question.value }),
      });
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || "Something went wrong.");
      output.textContent = result.answer;
      voiceButton.hidden = false;
      voiceButton.onclick = async () => {
        voiceButton.textContent = "Loading voice…";
        try {
          const voiceResponse = await fetch("/api/voice", {
            method: "POST",
            headers: { "Content-Type": "application/json", "X-CSRFToken": document.querySelector('meta[name="csrf-token"]').content },
            body: JSON.stringify({ text: result.answer }),
          });
          if (!voiceResponse.ok) throw new Error("Voice output is unavailable.");
          if (answerAudio) URL.revokeObjectURL(answerAudio);
          answerAudio = URL.createObjectURL(await voiceResponse.blob());
          const audio = new Audio(answerAudio);
          audio.onended = () => { voiceButton.textContent = "▶ Play answer"; };
          await audio.play();
          voiceButton.textContent = "Ⅱ Playing answer";
        } catch (error) {
          output.textContent = `${result.answer}\n\n${error.message}`;
          voiceButton.textContent = "▶ Play answer";
        }
      };
    } catch (error) {
      output.textContent = error.message;
    } finally {
      submit.disabled = false;
    }
  });
}

drawSpendingChart();
drawReportChart();
window.addEventListener("resize", () => {
  drawSpendingChart();
  drawReportChart();
});