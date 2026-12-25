# PayFlow AI – Intelligent Customer Operations Agent

> **PayFlow AI** is a bilingual AI-powered customer operations platform designed for digital banking and FinTech environments. It combines Retrieval-Augmented Generation (RAG), multilingual semantic search, persistent vector indexing, and structured backend services to provide policy-grounded customer support.

Unlike conventional chatbots that rely solely on language model responses, PayFlow AI retrieves relevant business policies, validates supporting citations, and abstains when sufficient evidence is unavailable.

---

## 🚀 Key Innovation: Grounded AI vs. Generic Chatbots

Traditional chatbots often generate responses based on their pretrained knowledge, which can lead to outdated or unsupported answers.

**PayFlow AI follows an evidence-based approach.**

- Retrieves relevant information from a bilingual Arabic/English policy knowledge base.
- Uses semantic similarity rather than relying exclusively on keyword matching.
- Generates responses grounded in retrieved policy evidence.
- Validates citations before accepting an answer.
- Abstains when the retrieved evidence is insufficient.
- Separates operational business data from the vector knowledge index.

The goal is to make AI-assisted customer operations more explainable, traceable, and reliable.

---

## ✨ Core System Capabilities

### 🧠 Bilingual Retrieval-Augmented Generation (RAG)

- **Knowledge Processing:** Loads, cleans, normalizes, and splits policy documents into manageable text chunks.
- **Multilingual Embeddings:** Uses Google's Gemini Embedding 2 to represent Arabic and English text as semantic vectors.
- **Semantic Retrieval:** Searches persistent FAISS indexes to retrieve policy passages relevant to user questions.
- **Grounded Responses:** Supplies retrieved evidence to the language model rather than relying on unsupported model knowledge.
- **Citation Validation:** Checks generated references against the actual retrieved evidence.
- **Safe Abstention:** Rejects unsupported answers when valid evidence is unavailable.

### 🔎 Persistent Vector Search

- Uses FAISS with `IndexFlatIP` for exact inner-product similarity search.
- Applies L2 normalization to vectors so inner-product ranking corresponds to cosine similarity.
- Maintains persistent index files separately from the application's relational database.
- Tracks chunk identifiers and index metadata.
- Supports incremental synchronization and safe index rebuilding.

### 🛡️ Reliability & Security

- Sanitizes untrusted user input and retrieved evidence.
- Rejects fabricated or invalid citation references.
- Uses fail-closed behavior when evidence validation fails.
- Separates development/demo behavior from production provider configuration.
- Redacts sensitive credentials from provider diagnostics.
- Restricts customer-facing retrieval to approved policy sources.

### 🖥️ Customer & Operations Interface

- **Customer Support:** Bilingual customer question-and-answer interface connected to the RAG API.
- **Operations Overview:** Displays backend health and system readiness.
- **Planned Modules:** Transactions, Complaints, and Agent Activity are identified as future integration areas and are not represented as completed backend capabilities.

---

## 🛠️ Technical Deep Dive (The "Engine Room")

### 1. Multilingual Vectorization & Semantic Representation

PayFlow AI uses **Gemini Embedding 2 (`gemini-embedding-2`)** to transform policy documents and customer questions into high-dimensional numerical vectors.

The current index uses **3,072-dimensional embeddings**.

This enables semantic retrieval across different formulations and languages. For example, a Syrian Arabic question can retrieve a relevant policy passage written in Modern Standard Arabic or English, provided the semantic representation is sufficiently close.

The embedding layer is abstracted behind provider interfaces:

- `GeminiEmbeddingProvider`: Generates real embeddings through Google's GenAI SDK.
- `MockEmbeddingProvider`: Provides an offline testing implementation without depending on live API access.

### 2. Persistent Vector Indexing with FAISS

PayFlow AI uses **FAISS (`IndexFlatIP`)** as its vector similarity search engine.

With L2-normalized embeddings, inner-product similarity is equivalent to cosine similarity.

The current persistent index contains **44 policy chunks** and is stored separately from the application database.

The index uses four supporting files:

| File | Responsibility |
|---|---|
| `index.faiss` | Stores the vector index. |
| `chunks.jsonl` | Stores text chunks and associated metadata. |
| `id_mapping.json` | Maps vector identifiers to chunk identifiers. |
| `index_meta.json` | Stores index configuration and metadata. |

The ingestion consistency check confirmed that the current index has no pending new or stale chunks.

### 3. Grounded Generation & Provider Abstraction

PayFlow AI separates language-model integration from the retrieval pipeline through an abstract `BaseLLMProvider` interface.

Current implementations include:

- **GroqLLMProvider:** Intended to connect to Groq-hosted ALLaM-2-7B (`allam-2-7b`) for production-oriented Arabic/English response generation.
- **MockLLMProvider:** Used for deterministic or extractive demo and testing workflows.

This abstraction allows another compatible generation provider to be integrated through a separate adapter without redesigning the retrieval components.

**Provider Status:** The live Groq API currently encounters an external HTTP 403 Cloudflare restriction. Successful live ALLaM generation has not yet been verified. Mock-based demonstrations must not be interpreted as proof of live ALLaM inference.

### 4. Evidence Validation & Safe Abstention

A generated response is not automatically accepted.

The system validates citation references against the evidence retrieved for that request.

Its safety behavior includes:

- Expanding grouped citation references.
- Rejecting fabricated citation identifiers.
- Rejecting answers without valid supporting citations.
- Sanitizing untrusted evidence markers.
- Returning `insufficient_evidence` when the required support is unavailable.

This creates a distinction between generating plausible language and producing an answer supported by the application's knowledge base.

### 5. Relational Data vs. Vector Knowledge Storage

PayFlow AI uses two separate storage mechanisms for different responsibilities:

| Storage | Technology | Purpose |
|---|---|---|
| Operational Database | SQLite + SQLAlchemy | Customers, employees, merchants, transactions, transaction events, complaints, and complaint activities. |
| Semantic Knowledge Index | FAISS | Policy embeddings, searchable chunks, and vector metadata. |

The operational database contains synthetic development data rather than real customer banking records.

Its verified dataset includes:

- 25 customers.
- 6 employees.
- 7 merchants.
- 200 transactions.
- 1,041 transaction events.
- 90 complaints.
- 465 complaint activities.

A SQL dump is maintained at `backend/data/payflow_dump.sql`.

The database seeders are designed to be **idempotent**, meaning repeated execution does not blindly duplicate existing records.

### 6. Backend API Architecture

The backend is built with **FastAPI**, using Python, SQLAlchemy, and Pydantic.

Current integrated endpoints include:

| Endpoint | Method | Responsibility |
|---|---|---|
| `/health` | GET | Reports backend and RAG readiness. |
| `/api/v1/rag/ask` | POST | Processes customer questions through the RAG pipeline. |

FastAPI provides request validation, structured response handling, HTTP error management, and automatically generated OpenAPI documentation.

The application has separate production and demo entry points:

- `backend/app/main.py`: Production-oriented application configuration.
- `backend/app/demo.py`: Explicit mock-based demo application.

### 7. Frontend Architecture

The user interface is built with:

- **React 19:** Component-based user interface.
- **TypeScript:** Static typing and safer API data contracts.
- **Vite:** Development server and production build tooling.

The frontend communicates with the backend through a centralized `PayFlowApiClient`.

This separation allows backend implementation details, such as embedding or generation provider changes, to evolve without requiring frontend changes as long as API contracts remain compatible.

---

## 📊 Engineering Verification & Test Results

The current Windows acceptance verification reported:

| Validation | Result |
|---|---|
| Backend automated tests | 70 passed, 2 skipped |
| Frontend tests | 7 passed |
| TypeScript type checking | Passed |
| Frontend production build | Passed |
| RAG mock smoke tests | Passed |
| FAISS ingestion consistency | 44 chunks, 0 pending |
| SQLite integrity check | Passed |
| Foreign-key integrity check | No violations |

Two backend tests were skipped because they require explicit live-provider test configuration.

These results demonstrate local functional and integration verification. They do not establish production-scale performance or live ALLaM generation quality.

---

## 💻 Technology Stack

| Domain | Technology |
|---|---|
| **Language** | Python |
| **Backend Framework** | FastAPI |
| **Frontend Framework** | React 19 |
| **Frontend Language** | TypeScript |
| **Development & Build Tool** | Vite |
| **Data Validation** | Pydantic |
| **ORM** | SQLAlchemy |
| **Operational Database** | SQLite |
| **Embedding Model** | Gemini Embedding 2 |
| **Vector Search** | FAISS (`IndexFlatIP`) |
| **Generation Provider** | Groq API – ALLaM-2-7B target |
| **Testing** | unittest, Vitest |
| **API Documentation** | OpenAPI / Swagger UI |

---

## 🗺️ Current Implementation Status

| Capability | Status |
|---|---|
| Bilingual Policy RAG | Implemented |
| Gemini Embedding Integration | Implemented and locally verified |
| Persistent FAISS Index | Implemented and verified |
| Citation Validation | Implemented and tested |
| Safe Abstention | Implemented and tested |
| Mock Demo Mode | Implemented |
| Live ALLaM Generation | Pending external provider verification |
| Transaction Tracking API | Planned |
| Complaint Intelligence API | Planned |
| Application-level Agent Orchestrator | Planned |

---

## 🔧 Getting Started

### 1. Clone the Repository

```bash
git clone https://github.com/lanaalshaikh06-dotcom/PayFlow-AI.git
cd PayFlow-AI
```

### 2. Configure the Backend

Create and activate a Python virtual environment, then install the backend dependencies:

```powershell
python -m venv backend/.venv
backend/.venv/Scripts/Activate.ps1

pip install -r backend/requirements.txt
```

Configure the required environment variables in `backend/.env` using `backend/.env.example` as a reference.

Never commit `.env` or expose API credentials.

### 3. Run the Demo

From the repository root:

```powershell
.\scripts\Start-PayFlow-Demo.ps1
```

To stop the demo:

```powershell
.\scripts\Stop-PayFlow-Demo.ps1
```

The demo uses an explicit mock generation provider. It should not be confused with live ALLaM inference.

---

## 🎯 Project Vision

PayFlow AI aims to evolve from a bilingual policy-grounded support system into an intelligent customer operations platform integrating transaction tracking, complaint intelligence, and tool-using AI orchestration.

The engineering direction emphasizes evidence-based answers, secure business-data access, modular provider integration, and testable system behavior.

---

**PayFlow AI – Building Trustworthy AI for Intelligent Customer Operations.**
