# <div align="center">WebCorC</div>

<div align="center">

**The Web-based Correctness-by-Construction (CbC) IDE**

[![Frontend](https://img.shields.io/badge/Frontend-Angular_21-dd0031.svg)](https://angular.io/)
[![Backend](https://img.shields.io/badge/Backend-Micronaut-black.svg)](https://micronaut.io/)
[![Build](https://img.shields.io/badge/Build-Docker-2496ed.svg)](https://www.docker.com/)

</div>

---

## 📖 Project Overview

**WebCorC** is a modern, web-based evolution of the Eclipse-based [CorC](https://github.com/KIT-TVA/CorC) tool. It provides a graphical and textual Integrated Development Environment (IDE) designed to support the **Correctness-by-Construction (CbC)** approach to software development.

### What is CbC?
Correctness-by-Construction is a methodology where programs are developed incrementally, guided by rigorous pre- and post-condition specifications. Instead of writing code and then testing it, developers use **refinement rules** that guarantee the correctness of the implementation at every step. WebCorC supports this workflow by:
- Allowing you to start with an abstract specification.
- Guiding you through a sequence of refinement steps.
- Verifying the correctness of each step using a deductive verifier.

> **Live Demo**: Try out the public instance at [corc.informatik.kit.edu](https://corc.informatik.kit.edu/)

For more in-depth information on the concepts, visit the [CorC Wiki](https://kit-tva.github.io/WebCorC/).

---

## ✨ Key Features

- **Web-Based IDE**: Accessible from any modern browser without complex local installation requirements for users.
- **Graphical & Textual Editing**: Flexible views to suit different development preferences.
- **Incremental Refinement**: Step-by-step guidance to build correct software.
- **Integrated Verification**: Built-in support for verifying refinement steps against formal specifications.
- **Detailed Verification Feedback**: Failed steps show which proof obligation failed and the cases KeY could not prove.
- **AI Assistance (Agentic CbC)**: AI agents explain why a step failed (Diagnoser) and suggest small fixes (Repairer). Every suggestion is checked by KeY and only applied after explicit user approval. See [AI Assistance](#-ai-assistance-agentic-cbc).
- **Modern Stack**: Built with performance and developer experience in mind using Angular and Micronaut.

---

## 🛠️ Technology Stack

### Frontend
- **Framework**: [Angular 21](https://angular.dev/)
- **Component Library**: [Angular Material](https://material.angular.io/) + Optimus UI (PrimeNG-based)
- **Styling**: [TailwindCSS](https://tailwindcss.com/)
- **Editor**: [Monaco Editor](https://microsoft.github.io/monaco-editor/) (VS Code engine)

### Backend
- **Framework**: [Micronaut](https://micronaut.io/)
- **Language**: Java 21
- **Database**: MongoDB (projects), RustFS / S3 (project files and proofs)
- **Verifier**: [KeY](https://www.key-project.org/) 3.0
- **AI**: KIT KI-Toolbox (default), OpenAI, Anthropic, xAI, Google
- **Build Tool**: Maven

### Infrastructure
- **Containerization**: Docker & Docker Compose
- **Reverse Proxy**: Caddy (production)

> **Browser Note**: WebCorC does not support WebKit-based browsers such as Safari.
> Please use browsers like Chrome, Edge, or Firefox.
---

## 🚀 Getting Started

You can run WebCorC entirely using Docker, or set up the development environment manually.

### Prerequisites
- **Git**
- **Docker** & **Docker Compose** (for containerized run)
- **Java 21 JDK** (for manual backend run)
- **Node.js** (for manual frontend run)

### Option 1: Quick Start (Docker)
The easiest way to get up and running is with Docker Compose. This will spin up the Frontend, Backend, Database, and Caddy server.

1.  **Clone the repository:**
    ```bash
    git clone https://github.com/KIT-TVA/WebCorC.git
    cd WebCorC
    ```

2.  **Create your environment file:**
    ```bash
    cp docker-compose.env.example docker-compose.env
    ```
    For the AI features, add an API key to `docker-compose.env`, for example `KIT_ACCESS_TOKEN` for the KIT KI-Toolbox.
    > `docker-compose.env` is git-ignored. Never commit API keys.

3.  **Start the development environment:**
    ```bash
    docker compose -f docker-compose.dev.yml up --build
    ```
    > **Tip**: Press `w` in the terminal after starting to enable **Hot Reloading** via Docker Compose Watch.

4.  **Access the application:**
    Open `http://localhost:4200` (frontend). The backend runs on `http://localhost:8080`.

#### Working with the development containers
- **Keep your data:** MongoDB (projects) and RustFS (project files) store their data in the named volumes `mongo-data` and `rustfs-data`. `docker compose ... stop`, `down` and rebuilds keep the data. Only `down -v` deletes it.
- **Rebuild one service after code changes** without touching the databases:
  ```bash
  docker compose -f docker-compose.dev.yml up -d --build --no-deps webcorc-backend
  docker compose -f docker-compose.dev.yml up -d --build --no-deps webcorc-frontend
  ```
- **Storage bucket:** the backend creates the bucket `webcorc-projectfiles` on startup. The S3 region must match the storage server (`S3_REGION`, default `us-east-1` for RustFS).
- **Predicates:** conditions that use predicates (e.g. `appears`, `partSort`) need the project's predicate file on the server. Save the project before verifying, otherwise KeY reports that it could not load the problem.

### Option 2: Manual Development Setup

If you prefer to run services individually for debugging or native performance:

#### Backend Setup
The backend exposes a REST API and verifies your CbC programs.

1.  Navigate to the backend directory:
    ```bash
    cd backend
    ```
2.  Run the application using the Maven wrapper:
    ```bash
    ./mvnw mn:run
    ```
    *The backend Swagger UI will be available at: `http://localhost:8080/swagger-ui`*

#### Frontend Setup
The frontend provides the user interface.

1.  Navigate to the frontend directory:
    ```bash
    cd frontend
    ```
2.  Install dependencies:
    ```bash
    npm install
    ```
3.  Start the development server:
    ```bash
    npm run ng serve
    ```
    *Access the frontend at: `http://localhost:4200`*

---

## 🤖 AI Assistance (Agentic CbC)

WebCorC can help when a refinement step cannot be verified. The AI only **suggests and explains**. Whether a step is correct is always decided by **KeY**, and nothing in the diagram changes without the user's approval.

### Verification feedback
When KeY cannot prove a step, the console shows which check failed and the cases KeY could not exclude, for example:
```
✖ "Assignment": KeY could not prove that the statement establishes the postcondition.
ⓘ Unproven case: i <= 1 and i >= 0
```
If a step was proven before and now fails only because its **pre- or postcondition was changed**, WebCorC says so directly ("Postcondition not reached" / "Precondition not sufficient") and shows the old and new condition. A code repair cannot fix this case, so no AI is asked.

### Agents on a failed step
| Button | Agent | What it does |
|---|---|---|
| 🔍 | **Diagnoser** | Explains in plain language why the step failed, with an example, the most likely culprit, and whether it is a real error or a KeY limitation. It changes nothing. |
| 🔧 | **Repairer** | Suggests up to 3 small changes to the step's own parts (statement, guard, invariant, variant, intermediate condition). It never changes the pre-/postcondition or global conditions. |

How the Repairer's proposals are checked:
1. WebCorC's parser checks the syntax and that only declared variables are used.
2. **KeY pre-checks** each proposal against the step's own checks and ranks it: *KeY: proven*, *not checked yet* (needs child steps), *could not check*, *still fails*.
3. The user reviews each proposal (old → new) and can **Accept**, **Edit** or **Reject** it. After Accept the step is verified again.
4. If no change to the step can work (e.g. the postcondition is unreachable), the Repairer says so instead of inventing code.

"Suggest a repair" in the diagnosis card passes the diagnosis to the Repairer (**Diagnose → Repair**). AI content is marked ✨ AI, KeY results are marked 🔒 KeY.

### Configuration
| Setting | Where | Default |
|---|---|---|
| AI API keys | `docker-compose.env` (`KIT_ACCESS_TOKEN`, `KIT_API_BASE_URL`, `OPENAI_ACCESS_TOKEN`, …) | – |
| Agent model | `frontend/src/app/services/agents/repair.service.ts` | KIT Claude Sonnet (the chat keeps its own model) |
| KeY time limit per proposal | `agents.precheck.timeout-seconds` in `application.yml` | 30 s |
| Rate limit for AI endpoints | `rate-limit` in `application.yml` | 10 / minute, 50 / hour per user |

API keys stay on the server and are never sent to the browser.

### Endpoints
| Endpoint | Purpose |
|---|---|
| `POST /editor/verify` | Verify a formula with KeY. Results include `proofResults` (failed check, status, open goals). |
| `POST /agents/diagnose` | Diagnoser for one step (`StepRequest`: step, variables, KeY results) |
| `POST /agents/repair` | Repairer for one step, with KeY pre-check of each proposal |

---

## 📂 Project Structure

```
WebCorC/
├── backend/                  # Micronaut Java API
│   └── src/main/java/edu/kit/cbc/
│       ├── agents/           # AI agents: diagnoser/, repairer/, shared StepRequest
│       ├── common/corc/      # CbC model, parsers, KeY proof generation
│       ├── editor/           # Verify/generate endpoints, LLM clients, rate limiting
│       └── projects/         # Projects (MongoDB) and project files (S3)
├── frontend/                 # Angular Single Page Application
│   └── src/app/
│       ├── components/       # Editor, console, AI chat, diagnosis and repair cards
│       └── services/         # Tree, verification, agents, projects
├── config/                   # Project-wide configurations (e.g., checkstyle)
├── data/                     # Persistent data storage (production)
├── docker-compose.yml        # Production composition
├── docker-compose.dev.yml    # Development composition
└── docker-compose.env.example # Template for docker-compose.env
```

## 📄 License

This project is licensed under the [Apache 2.0](LICENSE).
