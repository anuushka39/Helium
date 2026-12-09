# Privacy Policy – Helium

**Last Updated: December 9, 2026**

## 1. Introduction

Helium is an AI-powered browser extension that helps users understand and interact with webpage content by asking questions and receiving contextual answers.

This Privacy Policy explains how Helium collects, processes, uses, and stores information when users interact with the extension.

By using Helium, you acknowledge the data practices described in this policy.

## 2. Information We Process

To provide its functionality, Helium may process the following information:

- **Webpage URLs:** The URL of the active webpage to identify the page being discussed.
- **Website Content:** Relevant text extracted from the webpage to provide context for answering user questions.
- **User Questions:** Questions and prompts submitted through the extension.
- **Chat History:** Previous questions and answers to maintain conversational context.
- **Gemini API Key:** The API key voluntarily provided by the user to authenticate requests to Google's Gemini services.

Helium does not require users to provide their name, phone number, or personal account information to use its core functionality.

## 3. How We Use Information

The information processed by Helium is used exclusively to provide its core functionality.

Specifically, information is used to:

- Extract and process relevant webpage content.
- Generate contextual answers to user questions.
- Retrieve relevant information using retrieval-augmented generation (RAG).
- Maintain conversation context through chat history.
- Authenticate requests to Google's Gemini API using the user's own API key.

Helium does not use webpage content or conversations for advertising or unrelated profiling.

## 4. Third-Party Services

Helium relies on third-party infrastructure and AI services to operate.

### Google Gemini API

Helium uses Google's Gemini API for AI-powered responses and embedding generation.

The user's Gemini API key is used to authenticate requests. Relevant webpage content and user questions may be transmitted to Google's services as part of these requests.

Google's handling of this information is subject to its own privacy policies and terms.

### Render

Helium's backend API is hosted on Render. Webpage information, questions, and related requests are transmitted to the backend for processing.

### Redis

Helium uses Redis-based storage to maintain chat history and conversation context. Chat history is configured with a retention period of up to 30 days.

These services process information only as required to provide Helium's functionality.

## 5. API Key Handling

Helium follows a Bring Your Own Key (BYOK) approach.

Users provide their own Gemini API key rather than using a shared API key supplied by Helium.

The key is transmitted to the backend when required for API key verification and request processing.

Users should keep their API keys confidential and should not share them publicly.

## 6. Data Retention and Deletion

Chat history is configured to expire automatically after 30 days.

Users can clear their conversation history through the extension where the relevant functionality is available.

Information processed by third-party services may also be subject to those providers' own retention policies.

## 7. Data Security

Helium uses HTTPS for communication with its hosted backend and applies encryption to chat history.

However, no method of electronic transmission or storage can be guaranteed to be completely secure.

Users are responsible for keeping their API keys confidential.

## 8. Data Sharing and Sale

Helium does not sell users' personal information.

Information is transmitted to the backend, Google Gemini, and configured storage infrastructure only as necessary to provide the extension's functionality.

## 9. User Control

Users can:

- Choose whether to use Helium.
- Provide their own Gemini API key.
- Clear available chat history.
- Stop using the extension and revoke their Gemini API key through Google's available account controls.

## 10. Changes to This Policy

This Privacy Policy may be updated when Helium's functionality, infrastructure, or data practices change.

The latest version will be made available through the project's official GitHub repository.

## 11. Contact

For privacy-related questions or concerns, please contact:

**Email:** anushka150903@gmail.com

**Project:** Helium

**GitHub:** https://github.com/anuushka39/Helium