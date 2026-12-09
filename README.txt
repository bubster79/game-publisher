GAME PUBLISHER - AZURE MIGRATION
CST8918 Final Project | Azure Bicep

GITHUB REPOSITORY AND SUBMISSION CONTENTS
=========================================
For this assignment, I created separate GitHub repositories under my own
account so the Azure migration would not affect the owner's live application.

The ZIP contains the complete set of application and infrastructure code
files for my game-publisher repository. The same files are intended to be
available in the public repository at:

  https://github.com/bubster79/game-publisher

The link is provided as additional information only. It is not required to
review the code in the ZIP or to meet the assignment's submission format.

The following items are intentionally excluded from the submission:

  - Private game-content repository: the game materials are proprietary to
    the business. They are excluded to protect the owner's intellectual
    property and confidentiality.
  - GitHub secrets and access tokens: these are private security settings
    and must not be shared or included in source code.
  - Azure credentials and passwords: these are specific to the deployment
    environment and are excluded to prevent unauthorized access.

The submitted code and DEPLOYMENT.txt explain how to set up the application.
To reproduce a full deployment, a reviewer would need their own GitHub and
Azure configurations and a separate game-content repository containing
sample game materials. No access to the client's original repositories or
credentials is needed when using independent sample content.

1. THE ORIGINAL APPLICATION
===========================
The application is for a small corporate health and wellness business that
runs murder mystery games for companies to promote health and wellness in a
fun way. The web application was developed last month following several
discussions with the owner to define their requirements. It is currently
live under the owner's own GitHub account. The entire application and
generated websites were kept on GitHub to reduce costs for the owner.

The owner can create game websites without writing code. The host dashboard
allows the owner to create teams, assign game stations, share links and
track progress and survey answers. Teams can be archived without losing
their answers.

The original application uses two GitHub repositories (folders of files):

  game-content (private game files)
          |
          v
  game-publisher (application code)
          |
          v
  GitHub Actions runs build_game_site.py
          |
          v
  GitHub Pages displays the game websites and dashboard

The owner chooses which games to publish using published-games.txt in the
content repository. GitHub Actions runs the Python program that builds the
websites. Google Sheets stores the game data, such as team progress and
survey answers. Google Apps Script connects the websites to the spreadsheet.

  Game websites / dashboard --> Google Apps Script --> Google Sheets

2. MIGRATING TO AZURE
=====================
For this assignment, I am moving a copy of the application to Azure using
Bicep. Bicep allows me to describe the cloud resources in code instead of
creating each one manually in the Azure portal.

I am using separate GitHub repositories under my own account. The owner's
live application and existing game records will not be changed.

  Original application       New application
  --------------------       ---------------
  GitHub Pages          -->  Azure App Service
  Google Apps Script    -->  Python Flask application
  Google Sheets         -->  Azure SQL Database
  Website media files   -->  Azure Blob Storage
  GitHub Actions        -->  GitHub Actions (kept)

The game website generator and the familiar publishing process are kept.
The main change is where the application runs and where the data is stored.

  Host and players
         |
         v
  Azure App Service (website and Flask application)
         |
         +--> Azure SQL Database (game records)
         |
         +--> Azure Blob Storage (game assets)

The host uses the username 'host' and a password chosen during deployment.
Players use their assigned game links instead of creating accounts. Flask
checks that players have access to their assigned stations. A feature for
changing the host password through the dashboard can be added in the future.
Email survey summaries are not included in this migration; the old email
button remains but email delivery is not configured.

3. WHY I CHOSE THESE AZURE SERVICES
===================================
The application mainly displays prepared game pages and saves small amounts
of text. I chose a small, low-cost setup that can be expanded later.

Azure App Service (Basic B1)
  Runs the website and Python Flask application on one server instance.
  Azure manages the underlying servers and incoming web traffic. I do not
  need separate virtual machines or a dedicated load balancer. I included
  an optional Standard plan for automatic scaling (Microsoft, n.d.-e).

Azure SQL Database (Basic, 2 GB)
  Stores teams, station progress and survey answers. These are small records
  that fit well in database tables. Azure provides backups and local
  redundancy. Extra database servers or read replicas would increase costs
  without a clear need for this application (Microsoft, n.d.-a).

Azure Blob Storage (Standard LRS, Hot tier)
  Stores images and other game assets separately from the database. The
  storage container is private. Local redundancy (LRS) keeps copies of the
  data within one location at a lower cost than regional backup options.
  It does not protect against the loss of an entire region.

Networking and security
  A virtual network (VNet) gives the application a defined network path to
  SQL. A network security group (NSG) controls permitted traffic. A SQL
  service endpoint allows SQL to recognize the application subnet.

  App Service --> VNet subnet --> SQL service endpoint --> SQL Database

  Azure's built-in routing is sufficient, so custom routes and a separate
  internet gateway are not needed (Microsoft, n.d.-d). The website uses
  HTTPS. SQL has a restricted public endpoint, and Blob Storage has a public
  network endpoint but requires permission to read the private container.
  These are not private endpoints.

  Managed identities give Azure services their own identity so they can
  connect without database passwords or storage keys. Azure permissions
  (RBAC) and SQL permissions control what each identity can do.

  Four identities are used for different jobs:
    Infrastructure - creates resources and assigns Azure permissions.
    Publishing     - deploys the website and uploads assets.
    Database setup - creates tables and gives the application SQL access.
    Application    - reads assets and uses the database during games.

  GitHub uses OIDC, a way to sign in to Azure with short-lived credentials
  instead of a saved Azure password (GitHub, n.d.). The infrastructure
  identity has broad access within the project resource group, so its
  GitHub environment must be protected. The host password, app signing
  secret and game-content access token must be kept out of the code.

4. HOW THE PROJECT FILES WORK TOGETHER
=====================================
There are three main parts: creating Azure resources, publishing the
website and running the application.

A. Creating the Azure infrastructure
------------------------------------

  bootstrap.bicep (one-time GitHub identity setup)
          |
          | Set up GitHub using the identity details.
          v
  infrastructure.yml (GitHub Actions)
          |
          v
  main.bicep (main deployment file)
          |
          +--> modules/monitoring.bicep     - creates monitoring services
          +--> modules/infrastructure.bicep - creates Azure resources
          +--> modules/setup.bicep          - prepares the SQL database
          |          |
          |          v
          |    scripts/setup.sh
          |          +--> schema.sql        - creates tables
          |          +--> grant_runtime.sql - gives the app SQL access
          |
          +--> modules/alerts.bicep         - creates warning rules
          +--> modules/autoscale.bicep      - optional scaling
          +--> modules/budget.bicep         - optional budget alerts

bootstrap.bicep is run once to allow GitHub to connect securely to Azure.
infrastructure.yml then runs main.bicep, which calls smaller Bicep files
called modules. Each module has a separate job, making the code easier to
understand and reuse. The arrows show connections, not the exact order of
execution; Bicep handles resource dependencies.

Creating the database does not create the application's tables. setup.sh
runs the two SQL files in a temporary Azure container. It temporarily allows
its connection through the SQL firewall and attempts to remove that rule
when finished. This avoids having to create the tables manually (Microsoft,
n.d.-h). The setup identity remains the SQL administrator.

B. Building and publishing the website
--------------------------------------

  infrastructure.yml (after successful infrastructure setup)
          |
          v
  publish.yml <--- private game-content repository
          |
          v
  build_game_site.py (generates website files)
          |
          +--> Game assets --------> Blob Storage
          |
          +--> HTML + Python files -> App Service

publish.yml is the GitHub Actions workflow that builds and deploys the
website. It uses a read-only token to retrieve the private game files.
build_game_site.py creates the game pages, dashboard and game definitions.
requirements-build.txt lists the Python packages needed to build them.
The workflow also creates a release.txt file so the application knows which
version of the game assets to use.

I kept GitHub Actions because it already worked for the original application.
Azure Pipelines could do similar work, but changing platforms would add
unnecessary setup. Bicep is designed for Azure, while a tool such as Terraform
can also work with other cloud providers.

C. Running the website and dashboard
------------------------------------

  Host / player browser
          |
          v
        app.py
          |
          +--> Generated website pages
          +--> crud.py --> db.py --> SQL Database
          +--> storage.py ---------> Blob Storage

  app.py     - runs the website, checks access and handles requests.
  crud.py    - handles game actions, such as saving answers and archiving.
  db.py      - connects to SQL and saves or rolls back database changes.
  storage.py - retrieves private images and other game assets.

For example, when a player submits a survey, app.py receives the answer,
crud.py handles the game action and db.py saves the answer in SQL. The
host dashboard can then retrieve the player's progress and response.

Other files:
  requirements.txt        - Python packages needed to run the application.
  DEPLOYMENT.txt          - detailed instructions for setup and testing.
  tests/test_generator.py - tests the website generator locally.
  .gitignore              - keeps unnecessary local files out of GitHub.
  README.txt              - explains the project and design choices.

5. MONITORING, SCALING AND COSTS
================================
I added monitoring to help find problems and check whether more computing
power is needed (Microsoft, n.d.-c, n.d.-f).

  Azure resource metrics / selected logs --> Log Analytics
  Flask performance data --> Application Insights --> Log Analytics
  Azure Monitor --> Warning alerts --> Optional email notifications

Azure Monitor warns when average CPU or SQL usage is above 80% for 15
minutes, or when there are more than five server errors in five minutes.
Application Insights tracks request counts and response times. Custom
performance data does not include passwords, team links or survey answers.
The /health check tests the website and a SQL connection, not every game
feature. Detailed access and query logs are not collected.

The same Bicep code supports two deployment options:

  Basic (default)              Standard (optional)
  ---------------              -------------------
  B1, one instance             S1, one or two instances
  No automatic scaling         Automatic scaling based on CPU

Standard adds an instance when average CPU stays above 70% for 10 minutes
and removes one below 30% for 15 minutes. There is a five-minute wait
between scaling actions. These example settings need load testing. Both
options use the same database and storage setup. Basic costs less but a
single instance does not provide high availability (Microsoft, n.d.-b,
n.d.-e).

Small service plans, a two-instance limit, 30-day log retention and a
1 GB/day log ingestion cap help manage costs. An optional monthly budget
sends warnings at 80% and 100%. It does not stop spending. Azure hosting,
storage and monitoring can still cost money (Microsoft, n.d.-g).

6. DEPLOYING AND UPDATING THE APPLICATION
========================================
First deployment:

  Azure login --> bootstrap.bicep --> GitHub setup
      --> infrastructure.yml --> Azure resources and SQL setup
      --> publish.yml --> Website and health check

Later game updates:

  Add game files --> Edit published-games.txt --> Run publish.yml
      --> Updated game websites

The owner can still publish and unpublish games without changing the code.
Unpublishing makes game links unavailable but keeps SQL records. Azure
resources continue running and can incur costs. Bicep is not needed again
for ordinary game updates. DEPLOYMENT.txt contains the exact steps.

7. TESTING AND LIMITATIONS
==========================
Local checks in the previous package passed for Python, the website
generator, workflow files and shell scripts. The generator test covers
survey pages, archive controls and unpublishing. These checks do not prove
that the application works on Azure.

Before submission I still need to compile and validate Bicep, deploy to
Azure, test the website, database and storage connections, check the host
and player features, and verify monitoring and optional scaling.

  Azure deployment: Not yet verified.
  Deployment problems and solutions: To be added after testing.
  Automatic scaling test: Not yet performed.

The college subscription may restrict some resources or permissions. I
will document any problems and how they were resolved. If necessary, I
will use an authorized personal Azure subscription. The design is for a
small business, not a large enterprise, so more expensive infrastructure
is intentionally left out as explained above.

8. REFERENCES
=============
GitHub. (n.d.). Configuring OpenID Connect in Azure. GitHub Docs.
    https://docs.github.com/en/actions/how-tos/secure-your-work/security-harden-deployments/oidc-in-azure
Microsoft. (n.d.-a). Availability through local and zone redundancy.
    Microsoft Learn.
    https://learn.microsoft.com/en-us/azure/azure-sql/database/high-availability-sla
Microsoft. (n.d.-b). Autoscale common metrics. Microsoft Learn.
    https://learn.microsoft.com/en-us/azure/azure-monitor/autoscale/autoscale-common-metrics
Microsoft. (n.d.-c). Diagnostic settings in Azure Monitor. Microsoft Learn.
    https://learn.microsoft.com/en-us/azure/azure-monitor/platform/diagnostic-settings
Microsoft. (n.d.-d). Integrate your app with an Azure virtual network.
    Microsoft Learn.
    https://learn.microsoft.com/en-us/azure/app-service/overview-vnet-integration
Microsoft. (n.d.-e). Manage scale up and scale out in Azure App Service.
    Microsoft Learn.
    https://learn.microsoft.com/en-us/azure/app-service/manage-scale-up
Microsoft. (n.d.-f). Microsoft OpenTelemetry exporter for Azure Monitor.
    Microsoft Learn.
    https://learn.microsoft.com/en-us/python/api/overview/azure/monitor-opentelemetry-exporter-readme
Microsoft. (n.d.-g). Quickstart: Create a budget with a Bicep file.
    Microsoft Learn.
    https://learn.microsoft.com/en-us/azure/cost-management-billing/costs/quick-create-budget-bicep
Microsoft. (n.d.-h). Use deployment scripts in Bicep. Microsoft Learn.
    https://learn.microsoft.com/en-us/azure/azure-resource-manager/bicep/deployment-script-bicep
