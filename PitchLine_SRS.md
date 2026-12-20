# SOFTWARE REQUIREMENTS SPECIFICATION
## PitchLine Football Match Analysis and Automation Platform

**Document ID:** PL-SRS-001  \  **Version:** 2.0  \  **Status:** Academic Baseline  \  **Date:** 6 December 2026

| Document control | Details |
|---|---|
| Student / team | ______________________________ |
| Registration number | ______________________________ |
| Course / section | ______________________________ |
| Instructor | ______________________________ |
| Client / stakeholder | ______________________________ |
| Prepared by | ______________________________ |
| Reviewed by | ______________________________ |
| Approved by | ______________________________ |

## Revision history

| Version | Date | Author | Description | Approval |
|---|---|---|---|---|
| 0.1 | __________ | __________ | Initial draft | __________ |
| 1.0 | __________ | __________ | First approved baseline | __________ |
| 2.0 | 06-Dec-2026 | Project team | Expanded professional SRS and UML models | Pending |

## Table of contents
1. Introduction  \ 2. Overall description  \ 3. Stakeholders and user classes  \ 4. System context and assumptions  \ 5. Functional requirements  \ 6. External interface requirements  \ 7. Data requirements  \ 8. Non-functional requirements  \ 9. System models  \ 10. Verification and acceptance  \ 11. Risks and future scope  \ 12. Appendices

# 1. Introduction

## 1.1 Purpose
This Software Requirements Specification defines the requirements for PitchLine, a football match analysis and automation platform. The document establishes a common agreement between the project team, instructor, reviewers, and future maintainers about what the system shall do, how it shall behave, its limitations, and how its implementation will be evaluated. It describes the current minimum viable product (MVP) and identifies extensions that are intentionally outside the MVP boundary.

## 1.2 Product vision
PitchLine turns recorded football footage into structured, explainable football intelligence. Computer vision detects and tracks visible players and the ball. A metrics layer converts those tracks into transparent statistics. Deterministic analysis agents and an optional local language model produce readable summaries and candidate highlight explanations. A Streamlit dashboard brings the workflow together for a student or analyst.

## 1.3 Scope
The MVP includes video selection or upload, configurable sampled processing, YOLO detection, independent player and ball tracking, optional annotated-video rendering, JSON persistence, metric calculation, deterministic analysis agents, optional Ollama reporting, local fallback behavior, and dashboard presentation. The MVP does not provide official match statistics, guaranteed event detection, player identity, live professional-grade analysis, medical assessment, or historical match-data management.

## 1.4 Intended audience
This SRS is intended for the student development team, project supervisor, testers, demonstrators, analysts using the dashboard, and maintainers who may extend the prototype. The requirements are written to support implementation, testing, demonstrations, and academic assessment.

## 1.5 Definitions, acronyms, and conventions
- **MVP:** Minimum Viable Product.
- **YOLO:** You Only Look Once, the object-detection model used by PitchLine.
- **ByteTrack:** Multi-object tracking algorithm that maintains temporary trajectories.
- **Track ID:** A visual trajectory identifier; it is not a verified player identity.
- **Ollama:** Optional locally hosted service for language-model report generation.
- **Detection interval:** Number of video frames between detector executions.
- **Runtime artifact:** Generated JSON, MP4, or report file stored under `runtime/`.
- **Shall:** Mandatory requirement. **Should:** Recommended behavior. **May:** Optional behavior.

## 1.6 References
The specification is grounded in the current project files: `main.py` for video processing, `metrics.py` for metrics, `agents.py` for analysis agents, `app.py` for the dashboard, `requirements.txt` for dependencies, and the project handoff documents. The local YOLO weights file is `yolo11n.pt`.

# 2. Overall description

## 2.1 Product perspective
PitchLine is a local analytical application composed of five cooperating layers. The dashboard accepts settings and displays results. The processing pipeline reads video frames and calls YOLO and ByteTrack. The metrics engine reads tracking JSON and calculates summaries. The agent layer creates evidence-grounded text and optional LLM output. The runtime artifact store contains intermediate and final files.

## 2.2 Major capabilities
1. Select an uploaded football video or use a project sample.
2. Configure sampling interval, inference image size, confidence, duration, and preview generation.
3. Detect persons and sports balls in sampled frames.
4. Track players and balls separately and retain valid tracker IDs.
5. Write timestamps, bounding boxes, confidence values, and track IDs.
6. Calculate player movement in image pixels and ball visibility statistics.
7. Produce deterministic match analysis and candidate highlights.
8. Optionally call Ollama with metrics JSON only.
9. Fall back to local rules when the LLM is unavailable.
10. Display results, warnings, limitations, and optional annotated output.

## 2.3 System boundary
Inside the boundary are the dashboard, processing code, model invocation, trackers, metrics, agents, and generated artifacts. Outside the boundary are the operating system, Python packages, the supplied video/model files, optional Ollama service, and the human interpretation of results.

## 2.4 Operating environment
The system runs in a Python environment on Windows or another compatible desktop platform. It requires the packages in `requirements.txt`, a compatible Ultralytics model, readable video codecs, and sufficient CPU/GPU and disk resources. The dashboard is launched with Streamlit. Ollama is optional and runs as a local HTTP service.

## 2.5 Design and implementation constraints
The current system is synchronous and local. The generic COCO model is not football-specific. It does not identify named players or teams. Image movement is not physical distance. Sampling improves speed but reduces temporal density. The system must clearly separate measured facts from interpretation and must not present unsupported football events as facts.

# 3. Stakeholders and user classes

| Stakeholder | Interest | Responsibilities / concerns |
|---|---|---|
| Student team | Deliver a working, explainable prototype | Implement, test, document, and demonstrate the system |
| Football analyst / student user | Obtain a quick match overview | Select settings, inspect evidence, review limitations |
| Supervisor / assessor | Evaluate scope and engineering quality | Review requirements, models, tests, and claims |
| Maintainer | Extend the prototype | Preserve schemas, modularity, and reproducibility |
| Optional LLM service | Generate readable report text | Receive only metrics JSON and return a response |

## 3.1 User stories
- As an analyst, I want to upload a match video so that I can analyze a selected clip.
- As an analyst, I want to reduce the detection frequency so that a long video can be processed on a laptop.
- As a reviewer, I want to see confidence and limitations so that I can judge whether a conclusion is supported.
- As a user, I want a local fallback so that report generation still works when Ollama is offline.
- As a maintainer, I want structured JSON so that later event detectors and databases can reuse the data.

# 4. System context, assumptions, and dependencies

## 4.1 Assumptions
The user supplies a recorded football video with a readable format. The model file exists and is compatible with Ultralytics. The local environment has permission to read input and write runtime artifacts. A selected Ollama model is installed only when LLM reporting is enabled.

## 4.2 Dependencies
PitchLine depends on Python, Streamlit, Ultralytics, Supervision, the compatible `trackers` package, OpenCV, NumPy, tqdm, Requests, the YOLO weights, and video codecs. Optional LLM output depends on Ollama availability and a selected local model.

## 4.3 Assumption impact
If model loading fails, the system cannot perform detection. If a video is unreadable, processing must stop with an error. If no ball survives confidence and tracking filters, the dashboard must show zero ball detections rather than infer that the ball was absent from the match.

# 5. Functional requirements

## 5.1 Input and configuration
**FR-01** The system shall accept MP4, MOV, AVI, and MKV video input through the dashboard.  \  **FR-02** The system shall support a default `match_video.mp4` when no upload is selected and the file exists.  \  **FR-03** The system shall report a clear error when the source file is missing or unreadable.  \  **FR-04** The system shall expose detection interval, image size, maximum duration, preview generation, Ollama enablement, and model selection controls.  \  **FR-05** The CLI shall expose source, output, model, confidence, IoU, interval, image size, duration, analysis-only, and data-output options.  \  **FR-06** The system shall reject intervals below 1 and inference sizes below 160 before processing begins.

## 5.2 Video detection and tracking
**FR-07** The system shall load the configured YOLO model before frame processing.  \  **FR-08** The system shall classify relevant detections as persons or sports balls using the configured class identifiers.  \  **FR-09** The system shall maintain separate trackers for players and balls.  \  **FR-10** The system shall discard invalid tracker IDs.  \  **FR-11** The system shall process only frames selected by the detection interval while respecting the maximum duration.  \  **FR-12** When preview mode is enabled, the system shall write an annotated video containing boxes, labels, confidence, traces, and ball markers.

## 5.3 Structured results
**FR-13** The system shall persist a tracking JSON artifact after processing.  \  **FR-14** Each record shall include frame number, timestamp, player detections, and ball detections.  \  **FR-15** Each detection shall include track ID, x/y position, width, height, and confidence.  \  **FR-16** The system shall store generated artifacts under `runtime/` when run through the dashboard.

## 5.4 Metrics
**FR-17** The metrics engine shall calculate duration, analyzed frames, detection interval, and unique player tracks.  \  **FR-18** It shall calculate visible samples, estimated visible seconds, image-pixel movement, and average confidence per track.  \  **FR-19** It shall calculate ball visibility percentage, number of ball detections, and ball average confidence.  \  **FR-20** It shall include limitations in the metrics output.  \  **FR-21** It shall return zero-valued ball metrics safely when no valid ball detection exists.

## 5.5 Agents and reports
**FR-22** The Match Analysis Agent shall create a deterministic summary using metrics only.  \  **FR-23** The Highlights & Report Agent shall generate movement-based candidate highlights when player metrics exist.  \  **FR-24** Candidate highlights shall be labelled as suggestions requiring human review.  \  **FR-25** When enabled, the system shall send metrics JSON, not raw video, to Ollama.  \  **FR-26** The system shall catch Ollama request and response errors.  \  **FR-27** When Ollama fails, the system shall preserve deterministic results and identify the local-rule fallback.

## 5.6 Dashboard
**FR-28** The dashboard shall show processing progress and completion or failure status.  \  **FR-29** It shall display metrics, the optional LLM report, deterministic agent panels, candidate highlights, limitations, and preview video.  \  **FR-30** It shall warn users when no ball detections survive current filters.  \  **FR-31** It shall not display stale results as current when a new processing run fails.

# 6. External interface requirements

## 6.1 Human interface
The Streamlit interface shall provide a labelled sidebar for input and settings and a main results area. Controls shall be understandable without reading source code. Status, warnings, errors, and limitations shall be visible. The interface shall distinguish measured metrics from generated interpretation.

## 6.2 Command-line interface
The command `python main.py <source_video>` shall support optional flags for output path, model, confidence, IoU threshold, detection interval, image size, maximum seconds, analysis-only mode, and JSON output path. `metrics.py` shall accept tracking JSON and output metrics JSON. `agents.py` shall accept metrics JSON and output agent JSON.

## 6.3 File interface
All JSON artifacts shall be UTF-8 encoded and human-readable. MP4 output shall be written only when preview mode is enabled. Existing artifacts may be replaced by a new run only after successful processing has produced the replacement.

## 6.4 External service interface
The optional Ollama integration shall POST to `/api/generate` with a model name, prompt, and non-streaming request. The prompt shall instruct the model not to invent goals, shots, possession, player names, or physical distances. Network failures shall invoke local fallback behavior.

# 7. Data requirements

## 7.1 Tracking data schema
The tracking artifact shall contain `video`, `fps`, `width`, `height`, `frames_analyzed`, `detection_interval`, `duration_seconds`, and `records`. A record contains `frame`, `timestamp_seconds`, `players`, and `ball`. Detection objects contain `track_id`, `x`, `y`, `width`, `height`, and `confidence`.

## 7.2 Metrics data schema
Metrics shall contain source video, duration, frame count, interval, unique player tracks, player summaries, ball metrics, and a limitations list. Player summaries are sorted by movement pixels in descending order.

## 7.3 Agent data schema
Agent output shall include Match Analysis Agent results, Highlights & Report Agent results, provider, model when applicable, and Ollama error information when fallback occurs.

## 7.4 Data quality and privacy
The system shall preserve numeric confidence values and timestamps from the pipeline. It shall not convert pixels to metres without calibration. The optional LLM integration shall transmit metrics JSON only. Users should avoid placing sensitive personal material in uploaded videos unless authorized.

# 8. Non-functional requirements

| ID | Category | Requirement / acceptance measure |
|---|---|---|
| NFR-01 | Usability | A new user shall be able to run the sample from the dashboard without modifying source code. |
| NFR-02 | Performance | The user shall be able to reduce workload using sampling, image size, and duration settings. |
| NFR-03 | Reliability | Ollama failure shall not remove deterministic metrics or local agent output. |
| NFR-04 | Explainability | Reports shall identify estimates, evidence, and limitations. |
| NFR-05 | Maintainability | Processing, metrics, agents, and UI shall remain separable modules. |
| NFR-06 | Portability | Paths and processing parameters shall be configurable rather than machine-specific. |
| NFR-07 | Reproducibility | Identical inputs, model, and settings should produce equivalent JSON structure and values within runtime variation. |
| NFR-08 | Safety of claims | The system shall not state unsupported official events or identities as facts. |
| NFR-09 | Recoverability | Invalid input shall result in an actionable message and no fabricated success result. |
| NFR-10 | Accessibility | Inputs shall have labels and output states shall be visible and understandable. |
| NFR-11 | Data minimization | Raw video shall not be sent to the optional LLM service. |
| NFR-12 | Scalability | The data schema shall support future event records, persistence, and background processing. |

# 9. System models

The accompanying `PitchLine_UML.drawio` file contains professionally separated UML views: system context/use cases, component architecture, activity workflow, sequence interaction, and domain class model. The diagrams use consistent actors, boundaries, interfaces, and artifact names.

## 9.1 Use-case model
The Analyst interacts with video selection, configuration, processing, metric inspection, report review, and artifact export. The optional Ollama service participates only in report generation.

## 9.2 Component model
The Dashboard calls the Processing Pipeline, which calls YOLO Detector and Player/Ball Trackers. Tracking JSON is consumed by the Metrics Engine. The Agents consume metrics and may call Ollama. Runtime artifacts are shared through the artifact store.

## 9.3 Activity model
The workflow validates input before processing. Invalid input follows an error path. Valid input proceeds through detection, tracking, persistence, metric calculation, agent generation, optional LLM/fallback, and result presentation.

## 9.4 Sequence model
The sequence shows the Analyst starting a run, Dashboard invoking Pipeline, Pipeline invoking detector/trackers, Metrics reading tracking JSON, Agents producing local results, optional Ollama interaction, and Dashboard displaying the final result.

## 9.5 Domain model
The domain model identifies MatchVideo, ProcessingConfig, TrackingRecord, Detection, MetricsSummary, PlayerMetric, AgentResult, and RuntimeArtifact. It distinguishes raw detections from derived metrics and interpretations.

# 10. Verification and acceptance

## 10.1 Verification strategy
Requirements shall be verified by inspection, unit-level checks of metrics and agents, integration runs of the CLI pipeline, dashboard demonstration, and failure-path testing. Tests shall use short clips where possible to control execution time.

## 10.2 Acceptance test cases
| ID | Scenario | Expected result |
|---|---|---|
| AT-01 | Run analysis-only on a valid short video | Tracking JSON is created with required fields. |
| AT-02 | Use a missing input path | Clear error is shown; no successful result is presented. |
| AT-03 | Use interval zero | Validation rejects the configuration. |
| AT-04 | Calculate metrics from valid tracking JSON | Required metric fields and limitations are produced. |
| AT-05 | Calculate metrics with no ball detections | Ball values are zero and a limitation/warning is visible. |
| AT-06 | Run agents with Ollama disabled | Both deterministic agents produce output. |
| AT-07 | Run agents while Ollama is unavailable | Local fallback is returned and error is recorded. |
| AT-08 | Enable preview generation | Annotated MP4 is written and displayed when valid. |
| AT-09 | Run dashboard with upload | Uploaded video is processed using selected settings. |
| AT-10 | Inspect output claims | No unsupported player identity, metres, possession, or official events are asserted. |

## 10.3 Definition of done
The MVP is complete when the documented pipeline runs on a valid sample, required JSON artifacts are generated, metrics and agent outputs are displayed, failures are understandable, UML models match the architecture, and known limitations are communicated in the interface and report.

# 11. Risks and future scope

| Risk | Impact | Mitigation |
|---|---|---|
| Ball is small or occluded | Missing ball detections | Larger image size, lower interval, football-specific model later |
| Generic model confusion | Incorrect detections | Confidence controls, limitations, evaluation dataset |
| Long processing time | Poor user experience | Sampling, duration limit, future background jobs |
| LLM hallucination | Misleading report | Metrics-only prompt, constraints, local fallback, human review |
| Track IDs change | Player comparison ambiguity | Label IDs as visual tracks, add identity module later |
| Disk/resource limits | Failed output | Validate paths and add resource monitoring later |

Future releases may add validated goals, shots, corners, possession intervals, team classification, player identity, manual correction, timestamped highlights, SQLite persistence, background jobs, authentication, deployment, evaluation metrics, and support for additional sports.

# 12. Appendices

## Appendix A: Current commands
```powershell
python main.py match_video.mp4 --analysis-only --max-seconds 300 --detect-every 5 --imgsz 640 --data-output tracking_data.json
python metrics.py tracking_data.json -o match_metrics.json
python agents.py match_metrics.json -o agent_results.json
streamlit run app.py
```

## Appendix B: Traceability summary
Input and configuration requirements map to `app.py` and `main.py`. Detection and tracking requirements map to `main.py`. Metric requirements map to `metrics.py`. Agent and fallback requirements map to `agents.py`. Dashboard presentation requirements map to `app.py`. Generated artifacts are stored under `runtime/`.

## Appendix C: Approval

| Role | Name | Signature | Date |
|---|---|---|---|
| Student / team | __________________ | __________________ | __________ |
| Supervisor | __________________ | __________________ | __________ |
| Client / assessor | __________________ | __________________ | __________ |
