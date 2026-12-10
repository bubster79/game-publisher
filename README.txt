GAME PUBLISHER � AZURE MIGRATION
================================
CST8918 Final Project | Infrastructure as Code | Azure Bicep

Supporting evidence: 
- Screenshots.pdf contains sample deployment screenshots, DeployedAzure.svg (image listing deployed infra details).
- Public repository: https://github.com/bubster79/game-publisher
    - in this repo, under Github Actions, Workflows:
        Provision Azure and publish: Used for the initial deployment or infrastructure changes. Publishing starts automatically only after infrastructure deployment and database initialization succeed.
        Publish games to Azure: Used for normal game content updates, without redeploying infrastructure.


1. PROJECT OVERVIEW
-------------------

Instead of building a simple application for this assignment, I chose to migrate an
application I had already built and deployed. I wanted to apply Infrastructure as Code (IaC)
using Azure Bicep and learn how to move an existing application to Azure.

I built the application for a small corporate health and wellness business that runs murder
mystery games. The owner can create websites for in-person, hybrid and online games without
writing code. I reused the generator, dashboard and publishing workflow. I used my own
GitHub repositories to avoid affecting the client's original application.


2. EXISTING APPLICATION
-----------------------

The public game-publisher repository holds the Python generator and GitHub workflows. The
private game-content repository holds the game materials. The host creates folders with
numbered PDFs, images, videos and text files. Text files provide video links, feedback
questions and settings. The host selects games in published-games.txt and runs a workflow to
build the pages and dashboard. The original application was hosted on GitHub Pages.

Game host --> PDFs, media and text files
                  |
                  v
          Private game-content repo
                  |
                  v
Public game-publisher repo / GitHub Actions
                  |
                  v
          build_game_site.py
                  +--> Game pages
                  +--> Host dashboard

The dashboard lets the host create teams, assign stations, share links, track progress and
view feedback. Archiving teams keeps their game history. These features remain after
migration.


3. AZURE ARCHITECTURE AND DESIGN CHOICES
----------------------------------------

Host / players -- HTTPS --> App Service (Flask + HTML)
                                |
                                +--> Azure SQL Database
                                +--> Private Blob Storage

I chose a Basic B1 Linux App Service plan to run Flask and the game pages. Separate virtual
machines and a load balancer are not needed for this small application. Azure SQL Basic (2
GB) stores sessions, teams, progress and feedback. Standard LRS Blob Storage (Hot tier)
stores media separately from the application. These options help keep costs low (Microsoft,
n.d.-a, n.d.-e).


4. SECURITY AND NETWORKING
--------------------------

App Service --> VNet integration subnet --> SQL service endpoint --> SQL
                        |
                       NSG

App Service connects to SQL through a virtual network (VNet) subnet and a SQL service
endpoint. SQL requires Microsoft Entra authentication. A network security group (NSG) blocks
incoming subnet traffic. Default outgoing rules are used. SQL uses a restricted public endpoint, not a private endpoint. Blob Storage has
a public network endpoint, but its container is private and storage account keys are
disabled (Microsoft, n.d.-d).

GitHub signs in to Azure using OpenID Connect (OIDC) without a permanent Azure secret
(GitHub, n.d.). Four managed identities handle infrastructure, publishing, SQL setup and
application access. The infrastructure identity manages resources and roles in the project
group. The publishing identity has permissions limited to the web app and game storage
container. Flask uses its own identity to access SQL and Blob Storage without passwords or
keys. The setup identity remains SQL administrator.

The host password and signing secret are stored in a GitHub environment restricted to main.
A read-only token retrieves private game content. Flask checks player access before serving
private pages and media.


5. INFRASTRUCTURE DEPLOYMENT AND CI/CD
--------------------------------------

bootstrap.bicep --> GitHub variables and secrets
                          |
                          v
                infrastructure.yml --> main.bicep
                          |              +--> infrastructure
                          |              +--> monitoring / alerts
                          |              +--> autoscale / budget (optional)
                          |              +--> setup --> setup.sh --> SQL scripts
                          v
                     publish.yml --> Python generator
                          +--> Media --> Blob Storage
                          +--> Flask + HTML --> App Service
                          v
                    /health --> Dashboard link

Bicep modules group related resources. The setup.sh script runs in Azure, using schema.sql
and grant_runtime.sql to create tables and give the web app permissions. It removes the
temporary SQL firewall rule after setup and tries to remove it if setup fails (Microsoft,
n.d.-h). Publishing builds pages, uploads media into separate release folders and deploys
Flask and HTML. I chose Bicep for Azure and kept GitHub Actions rather than switching to
Azure Pipelines so I could reuse the publishing workflow.

Initial deployment: Sign in to an authorized Azure subscription, install Bicep, compile
bootstrap.bicep and main.bicep, and create a dedicated resource group. Upload the source
files to main. Create the infrastructure GitHub environment restricted to main. Add
HOST_PASSWORD (16+ characters) and APP_SECRET (32+ characters) as environment secrets.
Generate and keep APP_SECRET using openssl rand -hex 32. Add repository secret
GAME_CONTENT_TOKEN and variable GAME_CONTENT_REPO. Run:

az deployment group create --name game-publisher-bootstrap \
  --resource-group rg-cst8918-game-publisher \
  --template-file bootstrap.bicep \
  --query properties.outputs.githubVariables.value --output json

Copy the nine bootstrap outputs into GitHub repository variables: AZURE_INFRA_CLIENT_ID,
AZURE_CLIENT_ID, AZURE_TENANT_ID, AZURE_SUBSCRIPTION_ID, AZURE_RESOURCE_GROUP,
AZURE_WEBAPP_NAME, AZURE_STORAGE_ACCOUNT, AZURE_PREFIX and AZURE_LOCATION. For this project, set
AZURE_LOCATION to canadaeast. Enable Actions and run Provision Azure and publish with basic.
It validates Bicep, creates resources, sets up SQL and calls publish.yml. For other
repositories, update the repository checks and OIDC settings.

Later updates: Edit the game files and published-games.txt, then run Publish games to Azure.
Unpublishing removes game pages but keeps SQL records. Normal game updates do not require
Bicep again.


6. MONITORING, SCALING AND COSTS
--------------------------------

I used Log Analytics, Application Insights and Azure Monitor. Alerts warn when average CPU
or SQL DTU usage is above 80% for 15 minutes, or server errors exceed five in five minutes.
Custom metrics track request counts and response times without full station links or survey
answers. HTTP access logs are disabled to protect station tokens (Microsoft, n.d.-c,
n.d.-f).

Basic B1 runs one instance. Optional Standard S1 can scale from one to two instances. It
adds an instance when average CPU is above 70% for ten minutes and removes one below 30% for
fifteen minutes, with a five-minute wait between scaling actions (Microsoft, n.d.-b,
n.d.-e). Small service plans, 30-day log retention, a 1 GB daily log limit and optional
budget alerts at 80% and 100% help manage costs. Budgets do not stop charges (Microsoft,
n.d.-g).


7. DEPLOYMENT RESULTS AND LIMITATIONS
-------------------------------------

I deployed using the college subscription in Canada East with Basic. The separate publishing
workflow took 2 minutes 51 seconds. Host login worked and /health returned HTTP 200, showing
Flask could connect to SQL. Azure showed 19 resources and seven successful deployments. The
SQL firewall blocked a query-editor connection. I left the firewall unchanged.

Assumptions and limitations: The subscription must allow the required services, permissions
and quotas. The health check does not test all game features or Blob Storage. Full game and
private-media tests, Standard scaling, budget alerts and email notifications were not
verified. Local generator tests use python -m pytest -q after installing
requirements-build.txt and pytest. Basic has no high availability. Email delivery is not
configured, and historical reporting is not included. Private content and secrets are
excluded. Old media releases can add costs. Finish active games before republishing and
remove only unused releases. Clean up only the project resources to avoid further charges.


8. DEPLOYMENT ERRORS AND RESOLUTIONS
------------------------------------

Bicep compilation (BCP120). Principal IDs were not available when Bicep needed to name role
assignments. I used resource IDs for the names and kept principal IDs for assigning
permissions.

GitHub authentication (AADSTS700213). Azure rejected the GitHub login. I updated both OIDC
subjects with the GitHub owner and repository IDs, then ran bootstrap again.

Regional quota. Canada Central had no B1 quota. I tested Canada East, removed temporary
resources and changed AZURE_LOCATION to canadaeast.

NSG rule rejection. The lab rejected custom Allow rules. I kept the incoming deny rule and
default outgoing rules, along with SQL endpoint and identity checks.

Missing tar command. The setup script could not extract sqlcmd. I used Python's tarfile
module instead and kept the checksum check.

Subnet already in use. Bicep tried to remove the subnet while App Service was using it. I
defined it inside the VNet and referenced it elsewhere.

Publishing timeout. GitHub reported a startup timeout although Flask was running. I added
--track-status false to az webapp deploy and kept the separate health check. Publishing then
succeeded. The exact cause was not confirmed.

The Node.js 20 warning from azure/login did not stop deployment.


9. REFERENCES
-------------

GitHub. (n.d.). Configuring OpenID Connect in Azure. GitHub Docs.
https://docs.github.com/en/actions/how-tos/secure-your-work/security-harden-deployments/oidc-in-azure

Microsoft. (n.d.-a). Availability through local and zone redundancy. Microsoft Learn.
https://learn.microsoft.com/en-us/azure/azure-sql/database/high-availability-sla

Microsoft. (n.d.-b). Autoscale common metrics. Microsoft Learn.
https://learn.microsoft.com/en-us/azure/azure-monitor/autoscale/autoscale-common-metrics

Microsoft. (n.d.-c). Diagnostic settings in Azure Monitor. Microsoft Learn.
https://learn.microsoft.com/en-us/azure/azure-monitor/platform/diagnostic-settings

Microsoft. (n.d.-d). Integrate your app with an Azure virtual network. Microsoft Learn.
https://learn.microsoft.com/en-us/azure/app-service/overview-vnet-integration

Microsoft. (n.d.-e). Manage scale up and scale out in Azure App Service. Microsoft Learn.
https://learn.microsoft.com/en-us/azure/app-service/manage-scale-up

Microsoft. (n.d.-f). Microsoft OpenTelemetry exporter for Azure Monitor. Microsoft Learn.
https://learn.microsoft.com/en-us/python/api/overview/azure/monitor-opentelemetry-exporter-readme

Microsoft. (n.d.-g). Quickstart: Create a budget with a Bicep file. Microsoft Learn.
https://learn.microsoft.com/en-us/azure/cost-management-billing/costs/quick-create-budget-bicep

Microsoft. (n.d.-h). Use deployment scripts in Bicep. Microsoft Learn.
https://learn.microsoft.com/en-us/azure/azure-resource-manager/bicep/deployment-script-bicep
