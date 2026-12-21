"""Write two sample reports for demonstrations to data/demo_reports/.

    python scripts/make_demo_reports.py

The project is invented; the cited papers are real. The R2 report contains
three deliberate mistakes, which the FINAL report corrects:

* the architecture diagram leaves out the Audit Logger the text describes;
* no module implements the clinician dashboard (objective 4);
* reference [4] is listed but never cited.
"""
from __future__ import annotations

import io
import textwrap
from pathlib import Path

import fitz
from PIL import Image, ImageDraw, ImageFont

OUT = Path(__file__).resolve().parent.parent / "data" / "demo_reports"

COMPONENTS = {  # name: (column, row, description)
    "Wearable Sensor Node": (0, 0, "Wrist-worn device that samples ECG at 128 Hz and sends frames over BLE to the gateway hub."),
    "Gateway Hub": (1, 0, "Receives BLE frames, buffers up to 60 seconds and forwards them to the edge compute node."),
    "Edge Compute Node": (2, 0, "ARM board that extracts features, runs the anomaly model and passes events to the alert dispatcher."),
    "Alert Dispatcher": (2, 1, "Stores each alert on disk and forwards it over MQTT to the cloud sync service, retrying after an outage."),
    "Cloud Sync Service": (1, 1, "Receives alerts, removes duplicates and serves the clinician dashboard and the audit logger."),
    "Clinician Dashboard": (0, 1, "Web page with live vitals and the alert queue. Reads from the cloud sync service."),
    "Audit Logger": (1, 2, "Append-only log of every alert and clinician action, written by the cloud sync service."),
}
ARROWS = [("Wearable Sensor Node", "Gateway Hub"), ("Gateway Hub", "Edge Compute Node"),
          ("Edge Compute Node", "Alert Dispatcher"), ("Alert Dispatcher", "Cloud Sync Service"),
          ("Cloud Sync Service", "Clinician Dashboard"), ("Cloud Sync Service", "Audit Logger")]
MODULES = [
    ("Sensor Ingestion", "Reads BLE frames, removes duplicates and emits one sensor stream within the 50 ms budget.", "Wearable Sensor Node, Gateway Hub"),
    ("Anomaly Detector", "Computes windowed ECG features and classifies each window with a quantised 1-D CNN.", "Edge Compute Node"),
    ("Alert Dispatch", "Keeps alerts in a durable store-and-forward queue and publishes them over MQTT.", "Alert Dispatcher, Cloud Sync Service"),
    ("Dashboard Interface", "Shows live vitals and the alert queue and records acknowledgements and dismissals.", "Clinician Dashboard"),
    ("Audit Log", "Hash-chained log of every alert raised, acknowledged or dismissed.", "Audit Logger"),
    ("Evaluation Harness", "Replays arrhythmia traces and injects network outages to measure accuracy, latency and alert loss.", "Edge Compute Node, Alert Dispatcher"),
]
REFERENCES = [
    'S. Kiranyaz, T. Ince, and M. Gabbouj, "Real-time patient-specific ECG classification by 1-D convolutional neural networks," IEEE Transactions on Biomedical Engineering, vol. 63, no. 3, pp. 664-675, 2016.',
    'A. Y. Hannun et al., "Cardiologist-level arrhythmia detection and classification in ambulatory electrocardiograms using a deep neural network," Nature Medicine, vol. 25, pp. 65-69, 2019.',
    'W. Shi, J. Cao, Q. Zhang, Y. Li, and L. Xu, "Edge computing: Vision and challenges," IEEE Internet of Things Journal, vol. 3, no. 5, pp. 637-646, 2016.',
    'R. A. Light, "Mosquitto: server and client implementation of the MQTT protocol," Journal of Open Source Software, vol. 2, no. 13, p. 265, 2017.',
    'M. Cvach, "Monitor alarm fatigue: an integrative review," Biomedical Instrumentation and Technology, vol. 46, no. 4, pp. 268-277, 2012.',
]


def diagram(names: list[str]) -> bytes:
    """Boxes with arrows that run edge to edge, so no line crosses a label."""
    width, height, gap_x, gap_y = 380, 130, 160, 140
    image = Image.new("RGB", (1540, 760), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype("arialbd.ttf", 30)

    def box(name):
        column, row, _ = COMPONENTS[name]
        x, y = 40 + column * (width + gap_x), 40 + row * (height + gap_y)
        return x, y, x + width, y + height

    for name in names:
        x0, y0, x1, y1 = box(name)
        draw.rectangle((x0, y0, x1, y1), fill="#eef3fb", outline="black", width=4)
        draw.text(((x0 + x1) / 2, (y0 + y1) / 2), name, fill="black", font=font, anchor="mm")
    for source, target in ARROWS:
        if source not in names or target not in names:
            continue
        a, b = box(source), box(target)
        if a[1] == b[1]:  # same row
            sign = 1 if b[0] > a[0] else -1
            start = (a[2] if sign > 0 else a[0], (a[1] + a[3]) / 2)
            end = (b[0] if sign > 0 else b[2], start[1])
            head = [end, (end[0] - 24 * sign, end[1] - 13), (end[0] - 24 * sign, end[1] + 13)]
        else:
            start, end = ((a[0] + a[2]) / 2, a[3]), ((b[0] + b[2]) / 2, b[1])
            head = [end, (end[0] - 13, end[1] - 24), (end[0] + 13, end[1] - 24)]
        draw.line((start, end), fill="black", width=5)
        draw.polygon(head, fill="black")
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    return buffer.getvalue()


class Report:
    def __init__(self) -> None:
        self.document = fitz.open()
        self._new_page()

    def _new_page(self) -> None:
        self.page, self.y = self.document.new_page(), 72

    def text(self, text: str, size: float = 10.5, bold: bool = False, after: float = 4) -> None:
        for line in textwrap.wrap(text, int(980 / size)):
            if self.y > 770:
                self._new_page()
            self.page.insert_text((64, self.y), line, fontsize=size, fontname="hebo" if bold else "helv")
            self.y += size * 1.45
        self.y += after

    def heading(self, text: str) -> None:
        if self.y > 690:
            self._new_page()
        self.y += 8
        self.text(text, 13, bold=True)

    def image(self, png: bytes) -> None:
        if self.y > 480:
            self._new_page()
        self.page.insert_image(fitz.Rect(64, self.y, 531, self.y + 231), stream=png)
        self.y += 252


def build(final: bool) -> fitz.Document:
    report = Report()
    text, heading = report.text, report.heading
    report.text("SmartHealth: Real-time Patient Monitoring System using Edge AI", 17, bold=True)
    text(f"{'Final' if final else 'R2'} project report. Sample report for a ReviewerLens demonstration; the project is fictional.")
    heading("Abstract")
    text("SmartHealth monitors at-risk patients with a wearable sensor and a nearby edge computer that detects cardiac "
         "irregularities on the device. Alerts are stored locally and forwarded when the network allows, so that an outage "
         "does not lose them, and clinicians handle them on a dashboard.")
    heading("1. Problem Statement")
    text("In-hospital monitoring sends every signal to a central server. When the network is slow or fails, early signs of "
         "cardiac deterioration can be missed, and lower-resource wards often have no continuous monitoring at all. A "
         "monitoring system is needed that detects events next to the patient and never loses an alert.")
    heading("2. Objectives")
    for number, objective in enumerate((
        "Design a wearable sensor data pipeline with less than 50 ms latency from sensor to edge node.",
        "Detect cardiac irregularities on the edge device in under 200 ms with at least 92 percent sensitivity.",
        "Deliver every alert despite network outages of up to 60 minutes.",
        "Provide a clinician dashboard with live vitals, an alert queue and an audit trail of every alert.",
        "Evaluate accuracy, latency and alert loss on a reproducible benchmark.",
    ), 1):
        text(f"{number}. {objective}", after=1)
    heading("3. Literature Survey")
    text("On-device ECG classification. Kiranyaz et al. [1] train a compact one-dimensional convolutional network for each "
         "patient and classify beats in real time, which shows that small models can run on wearable hardware. Hannun et al. "
         "[2] reach cardiologist-level performance on twelve rhythm classes from single-lead ambulatory ECG, but their deep "
         "network runs offline on a server. SmartHealth takes the compact design of [1] and uses the evaluation approach of [2].")
    text("Edge computing. Shi et al. [3] argue that processing data near its source reduces latency and bandwidth and keeps "
         "services working when the cloud is unreachable. They discuss health data as an example but do not measure an "
         "end-to-end alerting pipeline.")
    if final:
        text("Reliable messaging. Light [4] describes Mosquitto, an open-source MQTT broker with persistent sessions and "
             "delivery guarantees. It provides the store-and-forward behaviour needed for objective 3, although it does not "
             "report behaviour over hour-long outages in a clinical setting.")
        text("Clinician alerting. Cvach [5] reviews monitor alarm fatigue and finds that frequent false alarms make staff "
             "slower to respond. This motivates the triage queue and the audit trail in the dashboard of objective 4.")
    heading("4. Research Gap")
    text("The surveyed work covers on-device classification [1], accurate detection [2] and edge processing [3] separately. "
         "None of it evaluates detection latency and alert loss together in one system during network outages. SmartHealth "
         "addresses this gap.")
    heading("5. Proposed Approach")
    text("A wearable sensor node streams ECG to a gateway hub, which forwards it to an edge compute node running a quantised "
         "one-dimensional CNN. Detected events go to an alert dispatcher that stores them on disk and forwards them to a cloud "
         "sync service. The service feeds the clinician dashboard and an audit logger.")
    heading("6. System Architecture")
    text("The system has seven components, connected as shown in Figure 1.")
    report.image(diagram([n for n in COMPONENTS if final or n != "Audit Logger"]))
    text("Figure 1. System architecture of SmartHealth.")
    heading("7. Architecture Component Descriptions")
    for name, (_, _, description) in COMPONENTS.items():
        text(name, bold=True, after=0)
        text(description)
    heading("8. Modules")
    modules = [m for m in MODULES if final or m[0] != "Dashboard Interface"]
    for number, (name, description, _) in enumerate(modules, 1):
        text(f"M{number}: {name}", after=0)
        text(description)
    heading("9. Module-to-Architecture Mapping")
    for number, (name, _, mapped) in enumerate(modules, 1):
        text(f"M{number} {name}: {mapped}", after=1)
    heading("10. Implementation Methodology")
    text("The work is done in three iterations: the sensor pipeline and detector, then durable alerting with an outage "
         "injector, then the audit log and the benchmark. Each iteration ends with a full run of the regression tests.")
    heading("References")
    for number, reference in enumerate(REFERENCES if final else REFERENCES[:4], 1):
        text(f"[{number}] {reference}", after=2)
    return report.document


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for name, final in (("smarthealth_r2_with_mistakes.pdf", False), ("smarthealth_final_corrected.pdf", True)):
        with build(final) as document:
            document.save(OUT / name, deflate=True, garbage=3)
        print(OUT / name)
