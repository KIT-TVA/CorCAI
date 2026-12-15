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
- **Modern Stack**: Built with performance and developer experience in mind using Angular and Micronaut.

---

## 🛠️ Technology Stack

### Frontend
- **Framework**: [Angular 21](https://angular.dev/)
- **Component Library**: [Angular Material](https://material.angular.io/) + [OpenNG Optimus UI](https://www.npmjs.com/package/@openng/optimus-ui)
- **Styling**: [TailwindCSS](https://tailwindcss.com/)
- **Editor**: [Monaco Editor](https://microsoft.github.io/monaco-editor/) (VS Code engine)

### Backend
- **Framework**: [Micronaut 4.5.1](https://micronaut.io/)
- **Language**: Java 21
- **Verification**: [KeY 3.0.0](https://www.key-project.org/)
- **Database**: MongoDB
- **Build Tool**: Maven
- **Agent services**: Python 3.12 with FastAPI

### Infrastructure
- **Containerization**: Docker & Docker Compose
- **Reverse Proxy**: Caddy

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

2.  **Start the development environment:**
    ```bash
    docker compose -f docker-compose.dev.yml up --build
    ```
    > **Tip**: Press `w` in the terminal after starting to enable **Hot Reloading** via Docker Compose Watch.

3.  **Access the application:**
    Open your browser and navigate to `http://localhost:4200`.
> **Note**: AI features require a configured model provider. See [AI features](#ai-features) for KIT AI-Toolbox setup.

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

## AI features

### KIT AI-Toolbox models

The three KIT AI-Toolbox models appear first in the model menu. KIT GPT-5.6 Terra (`alias.medium-gpt`) is selected by default.

To enable KIT models, add the following to a `.env` file next to the Compose files:

```dotenv
KIT_AI_TOOLBOX_ACCESS_TOKEN='your-token'
```

Compose passes the token to the Java backend. The local `.env` file is ignored by Git. After changing it, recreate the backend container with `docker compose -f docker-compose.dev.yml up -d --force-recreate webcorc-backend` (or `docker compose up -d --force-recreate webcorc-backend` for production). A shell variable of the same name takes precedence over `.env`.

### Strategist

The development and production Compose configurations include a Python backend for the stateless Strategist workflow. In the AI chat, enter `/strategist` to request a plan from the root precondition and postcondition, declared variables, global conditions, and the currently selected model. The proposal appears as a separate item in the chat timeline. It leaves the refinement tree and ordinary LLM chat history unchanged.

The Strategist returns an algorithm name, a short rationale, optional alternatives, auxiliary variables and material restrictions, plus a recursive tree outline using WebCorC node types (`STATEMENT`, `COMPOSITION`, `SELECTION`, `REPETITION`, and `SKIP`). A `STATEMENT` node contains an abstract intent. Concrete assignment code, sequence conditions, selection guards, and loop conditions are left to the Proposer. The outline omits editor IDs, coordinates, and proof state.

The prompt includes simplified outlines derived from the linear search and maximum element requests to illustrate the allowed node structure.

Each completed proposal has **Accept plan** and **Redirect** actions. Accept records the user's approval without applying any tree changes or starting the Proposer. Redirect records the user's feedback and requests a fresh Strategist plan from the specification and that feedback only. The new proposal is added as a separate chronological timeline item.

The Python backend calls the Java `/editor/askquestion` endpoint for model access. The Strategist sends its instructions with the user message and validates the response against its typed schema before returning it.

---

## 📂 Project Structure

```
WebCorC/
├── backend/            # Micronaut Java API
├── agentic/            # Python agent orchestration API
├── frontend/           # Angular Single Page Application
├── config/             # Project-wide configurations (e.g., checkstyle)
├── data/               # Persistent data storage (MongoDB, logs)
├── docker-compose.yml  # Production composition
└── docker-compose.dev.yml # Development composition
```

## 📄 License

This project is licensed under the [Apache 2.0](LICENSE).
