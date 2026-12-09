# \# AI Study Assistant

# 

# \*\*An intelligent, cloud-native learning platform powered by Retrieval-Augmented Generation (RAG).\*\*

# 

# AI Study Assistant transforms academic documents into interactive learning experiences through intelligent conversations, contextual question answering, automated summaries, structured study notes, and quiz generation.

# 

# Built with a modern full-stack architecture, the platform integrates large language models, semantic vector search, secure authentication, persistent cloud storage, and serverless deployment.

# 

# \*\*Live Application:\*\* \[ai-study-assistant-v3.vercel.app](https://ai-study-assistant-v3.vercel.app)

# 

# \*\*Source Code:\*\* \[GitHub Repository](https://github.com/gowthamchowdary-k/AI-Study-Assistant)

# 

# \---

# 

# \## 1. Project Overview

# 

# AI Study Assistant is designed to simplify the learning process by enabling students to interact directly with their academic materials using natural language.

# 

# Unlike conventional chatbots, the application implements a Retrieval-Augmented Generation pipeline that retrieves relevant information from uploaded documents before generating responses. When sufficient document context is unavailable, the assistant can provide clearly distinguished general knowledge responses.

# 

# The platform combines artificial intelligence, natural language processing, cloud computing, and modern software engineering principles into a unified learning environment.

# 

# \### Core Objectives

# 

# \- Simplify document-based learning through conversational AI.

# \- Generate relevant and context-aware responses.

# \- Automate academic content summarization and revision.

# \- Maintain persistent, user-specific learning environments.

# \- Provide secure and reliable cloud-based access.

# \- Reduce dependence on local infrastructure.

# 

# \---

# 

# \## 2. Key Features

# 

# | Feature | Description |

# |---|---|

# | Intelligent Question Answering | Ask natural language questions about uploaded academic documents. |

# | Retrieval-Augmented Generation | Retrieve semantically relevant document content before generating responses. |

# | PDF Summarization | Generate concise and structured summaries of academic materials. |

# | Study Notes | Convert document content into organized, revision-friendly notes. |

# | Quiz Generation | Generate practice questions and multiple-choice assessments. |

# | Concept Explanation | Simplify complex academic concepts using contextual explanations. |

# | Semantic Search | Retrieve relevant document chunks using vector embeddings and cosine similarity. |

# | Conversational Memory | Maintain persistent chat history and support contextual follow-up questions. |

# | Secure Authentication | User registration and login using JWT-based authentication. |

# | User Data Isolation | Enforce user-specific access to documents, conversations, and embeddings. |

# | Cloud Storage | Store uploaded PDFs in private Supabase Storage. |

# | Rich Text Rendering | Support Markdown, mathematical equations, tables, and syntax-highlighted code. |

# | Resumable Indexing | Process document embeddings in batches with indexing status tracking. |

# | Responsive Interface | Modern dark-themed interface designed for desktop and mobile accessibility. |

# 

# \---

# 

# \## 3. System Architecture

# 

# The application follows a modular, cloud-native architecture that separates presentation, application logic, AI processing, and persistent storage.

# 

# ```mermaid

# flowchart TD

# &#x20;   U\[User] --> F\[React and Vite Frontend]

# &#x20;   F -->|HTTPS REST API| B\[Flask Backend]

# &#x20;   B --> A\[JWT Authentication]

# &#x20;   B --> R\[RAG Processing Engine]

# &#x20;   B --> D\[Document Management]

# &#x20;   R --> G\[Google Gemini API]

# &#x20;   R --> E\[Embedding Generation]

# &#x20;   E --> V\[PostgreSQL and pgvector]

# &#x20;   D --> S\[Supabase Private Storage]

# &#x20;   A --> P\[Supabase PostgreSQL]

# &#x20;   B --> P

# &#x20;   V --> R

# &#x20;   G --> R

# &#x20;   R --> B

# &#x20;   B --> F

# ```

# 

# \### Architecture Layers

# 

# | Layer | Responsibility |

# |---|---|

# | Presentation Layer | User interface, authentication screens, document management, and conversational interaction. |

# | Application Layer | REST API routing, authorization, validation, and business logic. |

# | AI Processing Layer | Intent detection, embedding generation, context retrieval, prompt construction, and response generation. |

# | Persistence Layer | User accounts, conversations, document metadata, and vector embeddings. |

# | Storage Layer | Private cloud storage for uploaded PDF documents. |

# | Deployment Layer | Vercel multi-service deployment with unified application routing. |

# 

# \---

# 

# \## 4. Retrieval-Augmented Generation Pipeline

# 

# The RAG architecture consists of two primary workflows: document ingestion and intelligent response generation.

# 

# \### Document Ingestion

# 

# 1\. The authenticated user uploads a PDF document.

# 2\. The backend validates the document type and size.

# 3\. The document is uploaded to private Supabase Storage using a signed upload mechanism.

# 4\. Text is extracted using PyPDF.

# 5\. Extracted content is divided into manageable text chunks.

# 6\. Google Gemini generates vector embeddings for each chunk.

# 7\. Document chunks and embeddings are stored in PostgreSQL using pgvector.

# 8\. The document is marked as indexed and becomes available for semantic retrieval.

# 

# \### Query Processing

# 

# 1\. The user submits a natural language question.

# 2\. The backend validates authentication and request parameters.

# 3\. The intent detection module identifies the requested operation.

# 4\. A vector embedding is generated for the user query when document retrieval is required.

# 5\. Relevant document chunks are retrieved using cosine similarity.

# 6\. Retrieved content is filtered according to relevance.

# 7\. The prompt construction module combines the question, relevant context, and conversation history.

# 8\. Google Gemini generates the final response.

# 9\. The response is returned to the frontend and persisted in the conversation history.

# 

# \### Retrieval Strategy

# 

# The retrieval pipeline incorporates:

# 

# \- 3,072-dimensional vector embeddings.

# \- PostgreSQL-based semantic similarity search.

# \- Relevance threshold filtering.

# \- Intent-aware context selection.

# \- Adaptive document summarization.

# \- Conversation history management.

# \- Explicit separation of document-grounded responses and general knowledge.

# 

# \---

# 

# \## 5. Technology Stack

# 

# \### Frontend

# 

# | Technology | Purpose |

# |---|---|

# | React | Component-based user interface |

# | Vite | Frontend development and production build |

# | JavaScript | Application logic |

# | Tailwind CSS | Responsive styling and design |

# | React Markdown | Structured response rendering |

# | KaTeX | Mathematical equation rendering |

# | React Syntax Highlighter | Syntax-highlighted code blocks |

# 

# \### Backend

# 

# | Technology | Purpose |

# |---|---|

# | Python | Backend application development |

# | Flask | REST API framework |

# | PyPDF | PDF text extraction |

# | PyJWT | Token-based authentication |

# | NumPy | Numerical processing |

# | Google GenAI SDK | AI inference and embedding generation |

# | Supabase Python SDK | Database and cloud storage integration |

# 

# \### Artificial Intelligence and Database

# 

# | Technology | Purpose |

# |---|---|

# | Google Gemini | Large language model inference |

# | Gemini Embeddings | Semantic vector representation |

# | RAG | Context-aware response generation |

# | PostgreSQL | Persistent relational database |

# | pgvector | Vector storage and similarity search |

# | Supabase Storage | Private document storage |

# 

# \### Cloud and Development Infrastructure

# 

# | Technology | Purpose |

# |---|---|

# | Vercel | Cloud deployment and application hosting |

# | Supabase | Managed database and storage infrastructure |

# | Git | Version control |

# | GitHub | Source code management |

# | Docker | Containerized development support |

# | Python unittest | Automated backend testing |

# 

# \---

# 

# \## 6. Database Architecture

# 

# The application uses Supabase PostgreSQL as its persistent data layer.

# 

# | Table | Responsibility |

# |---|---|

# | `users` | User accounts and hashed passwords |

# | `messages` | Persistent conversation history |

# | `documents` | Document metadata and processing status |

# | `document\_chunks` | Extracted text chunks and vector embeddings |

# | `context` | User-specific conversational context |

# | `sources` | Document source information |

# | `rate\_limits` | Persistent request rate-limiting records |

# 

# Database migrations are maintained separately to support reproducible schema initialization and security configuration.

# 

# The pgvector extension enables semantic retrieval directly within PostgreSQL, eliminating the requirement for a separate locally hosted vector database.

# 

# \---

# 

# \## 7. Security and Reliability

# 

# The application incorporates security and reliability controls across authentication, storage, database access, and AI processing.

# 

# \### Authentication and Authorization

# 

# \- JWT-based authentication with token expiration.

# \- Secure password hashing.

# \- Server-side authentication and authorization.

# \- User-specific document ownership validation.

# \- Protected API endpoints.

# \- Persistent authentication rate limiting.

# 

# \### Database and Storage Security

# 

# \- PostgreSQL Row Level Security.

# \- Restricted database permissions.

# \- Server-side service credentials.

# \- Private document storage.

# \- Signed document upload mechanisms.

# \- User-specific document and conversation access controls.

# \- Controlled document deletion and associated embedding cleanup.

# 

# \### Application Reliability

# 

# \- Request validation and upload size restrictions.

# \- Batched and resumable document indexing.

# \- Document processing state management.

# \- AI provider timeout handling.

# \- Controlled retry mechanisms.

# \- Persistent rate limiting.

# \- Structured error responses.

# \- Context relevance filtering.

# \- Protection against stale document context.

# 

# Sensitive configuration values are maintained through environment variables and must never be committed to version control.

# 

# \---

# 

# \## 8. Project Structure

# 

# ```text

# AI-Study-Assistant/

# │

# ├── api/

# │   └── index.py

# │

# ├── backend/

# │   ├── app.py

# │   ├── auth.py

# │   ├── chatbot.py

# │   ├── config.py

# │   ├── database.py

# │   ├── embeddings.py

# │   ├── intent.py

# │   ├── memory.py

# │   ├── pdf\_reader.py

# │   ├── prompts.py

# │   ├── rate\_limiter.py

# │   ├── search.py

# │   ├── splitter.py

# │   ├── supabase\_client.py

# │   ├── providers/

# │   ├── routes/

# │   ├── services/

# │   ├── tests/

# │   └── requirements.txt

# │

# ├── frontend/

# │   ├── src/

# │   │   ├── components/

# │   │   ├── hooks/

# │   │   ├── pages/

# │   │   ├── services/

# │   │   ├── utils/

# │   │   ├── App.jsx

# │   │   └── index.css

# │   ├── package.json

# │   └── vite.config.js

# │

# ├── supabase/

# │   └── migrations/

# │       ├── 000\_baseline\_schema.sql

# │       ├── 001\_production\_migration.sql

# │       └── 002\_security\_hardening.sql

# │

# ├── .env.example

# ├── .gitignore

# ├── .vercelignore

# ├── .python-version

# ├── docker-compose.yml

# ├── package.json

# ├── requirements.txt

# ├── vercel.json

# └── README.md

# ```

# 

# \---

# 

# \## 9. Getting Started

# 

# \### Prerequisites

# 

# Ensure the following are available before running the application locally:

# 

# \- Python 3.11 or 3.12

# \- Node.js 22.x

# \- npm

# \- Git

# \- Supabase account and project

# \- Google Gemini API key

# 

# \### Step 1: Clone the Repository

# 

# ```bash

# git clone -b vercel-development https://github.com/gowthamchowdary-k/AI-Study-Assistant.git

# 

# cd AI-Study-Assistant

# ```

# 

# \### Step 2: Configure Supabase

# 

# 1\. Create a Supabase project.

# 2\. Enable the pgvector extension.

# 3\. Execute the SQL migrations located in `supabase/migrations/` in numerical order for a new database.

# 4\. Create a private storage bucket named `study-documents`.

# 5\. Configure the bucket to accept PDF documents with a maximum file size of 10 MB.

# 6\. Obtain the project URL and server-side API credentials.

# 

# \### Step 3: Configure the Backend

# 

# Create a Python virtual environment:

# 

# ```bash

# python -m venv .venv

# ```

# 

# Activate the virtual environment on Windows PowerShell:

# 

# ```powershell

# .\\.venv\\Scripts\\Activate.ps1

# ```

# 

# For Linux or macOS:

# 

# ```bash

# source .venv/bin/activate

# ```

# 

# Install backend dependencies:

# 

# ```bash

# cd backend

# pip install -r requirements.txt

# ```

# 

# Create a `.env` file inside the `backend` directory and configure the required environment variables.

# 

# Start the backend server:

# 

# ```bash

# python app.py

# ```

# 

# Backend development URL:

# 

# `http://127.0.0.1:5000`

# 

# \### Step 4: Configure the Frontend

# 

# Open a separate terminal from the project root:

# 

# ```bash

# cd frontend

# npm ci

# npm run dev

# ```

# 

# Frontend development URL:

# 

# `http://localhost:5173`

# 

# \---

# 

# \## 10. Environment Variables

# 

# Configure the following variables in `backend/.env` for local development and in Vercel Environment Variables for cloud deployment.

# 

# ```env

# AI\_PROVIDER=gemini

# 

# GEMINI\_API\_KEY=your\_gemini\_api\_key

# GEMINI\_MODEL=your\_supported\_gemini\_model

# 

# SUPABASE\_URL=your\_supabase\_project\_url

# SUPABASE\_KEY=your\_server\_side\_supabase\_key

# SUPABASE\_BUCKET=study-documents

# 

# JWT\_SECRET\_KEY=your\_secure\_random\_secret

# ```

# 

# | Variable | Description |

# |---|---|

# | `AI\_PROVIDER` | AI provider used for response generation. |

# | `GEMINI\_API\_KEY` | Google Gemini API authentication key. |

# | `GEMINI\_MODEL` | Supported Gemini generation model identifier. |

# | `SUPABASE\_URL` | Supabase project endpoint. |

# | `SUPABASE\_KEY` | Server-side Supabase credential. |

# | `SUPABASE\_BUCKET` | Private document storage bucket. |

# | `JWT\_SECRET\_KEY` | Secure secret used for signing authentication tokens. |

# | `OPENROUTER\_API\_KEY` | Optional credential for the OpenRouter provider. |

# 

# Generate a secure JWT secret using:

# 

# ```bash

# python -c "import secrets; print(secrets.token\_hex(32))"

# ```

# 

# \*\*Important:\*\* Never expose Gemini API keys, Supabase service credentials, or JWT secrets in frontend code or public repositories.

# 

# \---

# 

# \## 11. Cloud Deployment

# 

# AI Study Assistant is deployed on Vercel using a multi-service architecture, allowing the frontend and backend to operate under a unified application domain.

# 

# \### Deployment Configuration

# 

# | Component | Configuration |

# |---|---|

# | Hosting Platform | Vercel |

# | Frontend | React and Vite |

# | Backend | Flask |

# | Database | Supabase PostgreSQL |

# | Vector Database | pgvector |

# | File Storage | Supabase Storage |

# | AI Provider | Google Gemini |

# | Production Branch | `vercel-development` |

# | Deployment Configuration | `vercel.json` |

# 

# \### Deployment Procedure

# 

# 1\. Import the GitHub repository into Vercel.

# 2\. Select the `vercel-development` branch.

# 3\. Configure the project using the repository's `vercel.json`.

# 4\. Add the required server-side environment variables.

# 5\. Deploy the frontend and backend services.

# 6\. Configure production branch tracking.

# 7\. Verify authentication, document uploads, indexing, and AI response generation.

# 

# Production deployments are configured to trigger automatically when changes are pushed to the production branch.

# 

# \*\*Production URL:\*\* https://ai-study-assistant-v3.vercel.app

# 

# \---

# 

# \## 12. Testing and Quality Assurance

# 

# The application includes automated backend tests and frontend production build validation.

# 

# \### Backend Testing

# 

# ```bash

# cd backend

# python -m unittest discover -s tests -v

# ```

# 

# The test suites cover areas including:

# 

# \- Authentication and authorization.

# \- Document processing and lifecycle management.

# \- Semantic retrieval and context handling.

# \- Security controls and rate limiting.

# \- AI provider reliability.

# \- Text splitting and chunk generation.

# \- Database integration behavior using test doubles.

# 

# \### Frontend Build Validation

# 

# ```bash

# cd frontend

# npm ci

# npm run build

# ```

# 

# \### Dependency Validation

# 

# Backend:

# 

# ```bash

# pip check

# pip-audit -r requirements.txt

# ```

# 

# Frontend:

# 

# ```bash

# npm audit

# ```

# 

# Production functionality should also be validated through end-to-end testing of registration, login, document upload, indexing, question answering, document deletion, and session persistence.

# 

# \---

# 

# \## 13. Engineering Highlights

# 

# The project demonstrates the practical implementation of:

# 

# \- Full-stack application development.

# \- Retrieval-Augmented Generation architecture.

# \- Large language model integration.

# \- Semantic search and vector databases.

# \- RESTful API design.

# \- Secure authentication and authorization.

# \- Cloud database integration.

# \- Serverless application deployment.

# \- Persistent document lifecycle management.

# \- Modular software architecture.

# \- Automated testing and dependency auditing.

# 

# The migration from local SQLite and FAISS storage to Supabase PostgreSQL, pgvector, and private cloud storage enables persistent application state without depending on a serverless function's local filesystem.

# 

# \---

# 

# \## 14. Current Limitations

# 

# \- PDF is the currently supported document format.

# \- A maximum of one active PDF is supported per user.

# \- The maximum supported upload size is 10 MB.

# \- Image-only or scanned PDFs may require OCR capabilities that are not currently implemented.

# \- AI response availability and latency depend on external provider quotas and service availability.

# \- Generated responses may contain inaccuracies and should be verified for academic use.

# \- Cloud resource consumption is subject to the hosting and AI providers' usage limits.

# 

# \---

# 

# \## 15. Future Roadmap

# 

# Planned enhancements include:

# 

# \- Multi-document question answering.

# \- DOCX, PPTX, TXT, and image ingestion.

# \- OCR-based scanned document processing.

# \- Page-level source citations.

# \- Hybrid keyword and semantic retrieval.

# \- Streaming AI responses.

# \- Personalized learning recommendations.

# \- Adaptive quizzes and performance analytics.

# \- Exportable study notes and summaries.

# \- Enhanced observability and application performance monitoring.

# 

# \---

# 

# \## 16. Contributing

# 

# Contributions, feature suggestions, and bug reports are welcome.

# 

# 1\. Fork the repository.

# 2\. Create a dedicated feature branch.

# 3\. Implement and test your changes.

# 4\. Commit changes with a descriptive message.

# 5\. Submit a pull request for review.

# 

# Ensure that all contributions follow the existing project architecture, security practices, and coding standards.

# 

# \---

# 

# \## 17. Project Status

# 

# | Component | Status |

# |---|---|

# | Frontend Application | Deployed |

# | Backend API | Deployed |

# | Cloud Database | Integrated |

# | Vector Search | Integrated |

# | AI Integration | Operational |

# | Authentication | Implemented |

# | Document Management | Implemented |

# | Automated Deployment | Configured |

# 

# \---

# 

# \## 18. Acknowledgements

# 

# This project is built using technologies and developer platforms provided by:

# 

# \- Google Gemini

# \- Supabase

# \- Vercel

# \- PostgreSQL and pgvector

# \- React

# \- Flask

# \- The open-source developer community

# 

# \---

# 

# \## 19. Usage and Disclaimer

# 

# AI Study Assistant is developed for educational, research, and learning purposes.

# 

# AI-generated content should be used as supplementary learning material and independently verified where accuracy is important. Users should avoid uploading confidential or sensitive documents unless they understand the applicable data processing and storage policies.

# 

# \---

# 

# \*\*AI Study Assistant\*\*

# 

# \*Bridging artificial intelligence and education through intelligent, accessible, and context-aware learning.\*

