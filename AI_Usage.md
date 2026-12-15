# Journal for my ai usage

for the first day i used ai to help me fix my db connection problem 
also utilize AI to break down the requirements into jira like tickets
so i can have a clear understanding of the task requirements while learning at the same time 

now having a ticket i can starting developing and test the API's one by one probably the tools i will use for testing is Swagger and Postman (for api response source of truth)

this part is super important for me because it will be my one and only guide in starting the development

## How i used ai

I used GitHub Copilot in VS Code as a development assistant while completing this take-home.

AI assistance helped me:

- Interpret the assignment brief and break the work into incremental EM-style tasks.
- Understand the existing Python, FastAPI, PostgreSQL, Docker Compose, and mock utility API setup.
- Implement and explain the utility API client, ingestion flow, retry and failure handling, reading storage, APIs, dashboard, and focused tests.
- Diagnose development issues, including database-driver usage and Docker/Python environment questions.
- Plan test scenarios and interpret test, database, API, and dashboard output.

I ran the Docker commands and reviewed the resulting test and runtime output. The tests use a controlled HTTP transport and an isolated PostgreSQL schema rather than depending on the live mock service. I also manually exercised the application with the provided mock, including elevated 503 and duplicate rates.

AI-generated suggestions were reviewed and adjusted during implementation. I remain responsible for the submitted code and should be prepared to explain its behavior and design decisions during the review call.

# currently spent more than the 6-8 hours alloted for the task as i was diving deep on how python development works, currently 1:48 am december 15 ive been double,triple checking every ingestion and the readings, i encountered many problems along the way. mainly used ai for api development and  validating the ingestions output 

## Closing note

The notes at the beginning describe my initial plan; the sections above also describe how I used AI as development progressed. I used its suggestions to help understand and build the service, then ran the application and reviewed test, runtime, and stored-reading output myself. I am responsible for the final implementation and can explain the choices made in it.

