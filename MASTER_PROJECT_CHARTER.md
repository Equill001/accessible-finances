Accessible Finances

Master Research, Engineering, and Development Charter

Version 1.0

1. Current development status and ecosystem context

I am developing an interconnected ecosystem of open-source, accessibility-first, local-first software designed to promote independence, self-determination and technological accessibility for individuals with disabilities.

I have already begun developing the following applications:

* Accessibility Core: An early-alpha shared infrastructure for AI model management, dependency management, memory, contextual continuity, resource orchestration, application interoperability and eventual distributed computing.
* Accessible Archive: An existing application that has recently undergone revisions to accommodate the development of Accessibility Core.
* Analog Bridge: A separate application initiative focused on connecting analog and digital technologies.
* Accessible Finances: The next application and interdisciplinary research initiative within this ecosystem.

Before developing Accessible Finances, inspect the existing Accessibility Core architecture where its source code is available. Determine which capabilities have actually been implemented and which remain conceptual or experimental.

Accessible Finances should integrate with Accessibility Core wherever doing so is technically appropriate, while retaining complete standalone functionality.

Do not unnecessarily duplicate existing infrastructure. Do not assume that all planned Accessibility Core capabilities have already been implemented.

Maintain Accessible Finances as a separate, independently version-controlled software project.

2. Project identity and overarching purpose

Accessible Finances is an open-source, accessibility-first, local-first financial intelligence, automated trading, asset management and wealth development platform.

The project is also a disability-led interdisciplinary applied research initiative intersecting:

* Social work.
* Disability studies and disability justice.
* Computer science.
* Artificial intelligence.
* Economics.
* Financial management and accounting.
* Wealth management.
* Human-computer interaction.
* Assistive technology.
* Economic accessibility.

The purpose of this project is not exclusively to develop an accessible budgeting application, nor exclusively to develop a profitable trading bot.

Its overarching purpose is to investigate whether computational automation and artificial intelligence can function as accommodations that enable individuals with disabilities to independently manage, preserve and potentially grow their financial resources.

The software should actively perform financial research, analysis and authorized financial labor on behalf of the user rather than requiring continuous manual interaction.

3. Foundational research question

Can accessible, human-directed artificial intelligence and automated financial technologies produce meaningful net economic benefits for individuals with limited or fixed incomes under realistic financial, computational and accessibility constraints?

Traditional institutional algorithmic trading research frequently evaluates strategies using capital amounts that are inaccessible to individuals experiencing poverty.

This project deliberately approaches financial automation from the individual and household level rather than exclusively from an institutional or corporate perspective.

Generating an additional $10, $25, $50 or $100 may have substantial material significance for someone living on a fixed income, even if such amounts are considered insignificant by institutional investors.

Investigate whether these outcomes are realistically achievable, under what conditions they occur, and what financial or technological barriers prevent them.

Do not assume profitability. Establish it through reproducible experimentation.

4. Existing research and open-source technology

Before unnecessarily developing existing capabilities from scratch, conduct a technical and academic review of relevant research and open-source software.

Specifically investigate Cody Hurst’s Accessible Trade Terminal:

https://github.com/churst90/accessible-trade-terminal

Additional resources:

https://accessibletrader.com/

https://accessibletrader.com/developers

https://accessibletrader.com/manual

https://accessibletrader.com/status

https://blog.codyhurst.com/

Acquire the repository in a designated third-party research directory, preserving its original Git history, authorship, licensing and attribution.

Investigate its:

* Accessible user interface architecture.
* Screen reader implementation.
* Cryptocurrency integrations.
* Prediction-market integrations.
* Automated strategy execution.
* Simulated trading functionality.
* Strategy Lab research infrastructure.
* Backtesting methodology.
* AI capabilities.
* Published experiments and negative findings.
* Known bugs, limitations and unresolved problems.

The intention is to learn from and extend existing work rather than duplicate it or misrepresent another developer’s contributions.

Evaluate whether components can be integrated, independently replicated, extended or contributed back upstream.

Verify current licensing obligations before incorporating or distributing any third-party source code.

Also investigate Freqtrade, Hummingbot, QuantConnect LEAN, relevant backtesting libraries, financial analysis libraries and existing autonomous AI trading research.

Do not assume that an existing trading strategy is profitable merely because its source code is publicly available.

5. Core automated trading platform

Develop a modular trading infrastructure capable of supporting multiple financial markets and interchangeable trading engines.

The long-term architecture should accommodate:

Cryptocurrency markets

* Bitcoin.
* Ethereum.
* Dogecoin.
* Other user-authorized digital assets.
* Cryptocurrency spot trading.
* Portfolio management.
* Historical and live market analysis.

Prediction markets

* Kalshi.
* Other legally and technically supported prediction-market platforms.
* Cryptocurrency-related event contracts.
* Economic indicators.
* Inflation and interest rates.
* Corporate and financial events.
* Commodity-related predictions.

Sports betting is not a development priority and should be disabled in my default configuration.

Traditional financial markets

* Individual stocks.
* Exchange-traded funds.
* Long-term investments.
* Day trading.
* Foreign currencies.
* Commodities.
* Gold, silver and oil.
* Other supported financial instruments.

Physical and alternative assets

* Precious metals.
* Jewelry.
* Gemstones.
* Musical instruments.
* Collectibles.
* Other liquid and illiquid assets.

Not every market or asset class must be implemented during the first development phase.

Create standardized interfaces so additional providers, asset classes, strategies and execution engines can be introduced without restructuring the entire application.

6. Hybrid cross-market intelligence

One of the defining research objectives is to investigate cryptocurrency trading and cryptocurrency-related prediction markets simultaneously.

Cryptocurrency exchanges provide information about actual asset prices and trading activity.

Prediction markets provide imperfect market-implied expectations about future outcomes.

Develop a shared intelligence layer capable of evaluating information from both systems.

Investigate relationships involving:

* Cryptocurrency spot prices.
* Historical price movements.
* Trading volume.
* Market liquidity.
* Price volatility.
* Prediction-market contract prices.
* Estimated outcome probabilities.
* Contract settlement conditions.
* Time until contract expiration.
* Transaction fees and execution costs.
* Correlated financial exposure.

Allow agents to use prediction-market information when evaluating cryptocurrency strategies and cryptocurrency information when evaluating prediction-market strategies.

Allow hybrid portfolios to allocate capital across both markets.

Do not assume that cross-market differences represent guaranteed arbitrage opportunities.

Use publicly available or otherwise authorized information. Respect exchange rules, data-use restrictions and applicable legal requirements.

7. Human-directed collaborative intelligence

The application must support a collaborative relationship between the user and artificial intelligence.

The user should be able to describe observed patterns, financial ideas, hypotheses and trading strategies in ordinary language.

For example:

“I have noticed a possible relationship between Bitcoin price movements and the changing probabilities of short-duration Bitcoin prediction contracts. Help me investigate whether this relationship is statistically meaningful.”

The AI should help translate that observation into a measurable and reproducible experimental strategy.

It should identify relevant data, clarify assumptions, propose testing methods, identify weaknesses and evaluate outcomes.

The AI must be capable of challenging the user’s reasoning, and the user must be capable of correcting the AI.

Neither the user nor the AI should be treated as infallible.

Maintain a distinction between user instructions, AI recommendations, statistically supported findings, financial calculations and authorized execution rules.

The user retains ultimate authority over objectives, strategies, permissions and financial resources.

8. Customizable levels of automation

Provide several independently configurable operating modes.

Manual mode: The user independently controls all activities.

Monitoring mode: The software continuously monitors authorized markets and reports relevant developments.

Advisory mode: AI researches opportunities and provides explanations and recommendations without executing transactions.

Guided mode: The software walks the user through proposed actions using accessible, individually authorized steps.

Assisted execution mode: The software prepares transactions and executes them only after specific user approval.

Autonomous simulation mode: Agents independently execute experimental strategies using simulated money.

Bounded autonomous execution mode: A future capability allowing agents to execute real-money transactions independently within explicitly authorized financial, strategic and operational restrictions.

Users should be able to configure different automation levels for different accounts, agents, asset classes and strategies.

The initial implementation must remain simulation-only.

Real-money execution is a separate future development phase requiring additional security, research, regulatory and financial evaluation.

9. Experimental financial agents

Allow users to create multiple independently operating financial agents.

Each agent should have configurable:

* Name and purpose.
* Starting capital.
* Authorized markets.
* Authorized assets.
* Trading strategy.
* Research hypothesis.
* Risk tolerance.
* Maximum financial exposure.
* Maximum allowable losses.
* Operating schedule.
* Model assignments.
* Computational resources.
* Strategy modification permissions.
* Approval requirements.
* Performance objectives.

Agents should be capable of operating continuously in the background while the host computer remains available.

Users must be able to start, pause, inspect, modify and terminate agents independently.

Agents must be capable of choosing not to trade when available evidence does not justify a transaction.

Do not allow agents to increase their own permissions or financial allocations without authorization.

10. Experimental methodology and micro-capital research

Create a reproducible research laboratory that evaluates automated financial strategies at multiple capital levels.

Initial suggested simulated starting balances:

* $10.
* $25.
* $50.
* $100.
* $250.
* $1,000.
* $10,000.

These values must be customizable rather than permanently hard-coded.

Initially establish the following comparison groups:

* Cryptocurrency-only strategies using cryptocurrency information.
* Prediction-market-only strategies using prediction-market information.
* Cryptocurrency strategies informed by both markets.
* Prediction-market strategies informed by both markets.
* Hybrid strategies capable of allocating capital across both markets.

Separating information sources from permitted trading activities is important for determining whether improvements originate from additional information or additional investment opportunities.

Include appropriate comparison conditions, such as holding cash, passive cryptocurrency ownership, simple rule-based strategies and conventional statistical models.

Evaluate AI-assisted strategies against non-AI strategies.

Do not artificially eliminate transaction costs, minimum trade sizes, liquidity limitations or execution disadvantages associated with limited capital.

Distinguish historical backtesting, prospective paper trading and eventual real-money experimentation.

Prevent look-ahead bias, data leakage, survivorship bias and selective reporting.

Simultaneous agents observing identical market conditions must not automatically be treated as statistically independent experimental replications.

11. Performance measurement and economic significance

Develop comprehensive financial and research accounting.

Track:

* Initial capital.
* Available cash.
* Open positions.
* Total portfolio value.
* Realized gains and losses.
* Unrealized gains and losses.
* Transaction fees.
* Bid-ask spreads.
* Execution slippage.
* Minimum order restrictions.
* Maximum drawdown.
* Risk-adjusted returns.
* Prediction accuracy and calibration.
* Computational resource consumption.
* Electricity and operating costs.
* Time required to generate gains.
* Performance relative to relevant benchmarks.

Report both absolute financial gains and percentage returns.

Support customizable economic objectives, including determining whether an agent can generate an additional $10 in net financial value.

Measure unsuccessful outcomes as rigorously as successful outcomes.

Never report simulated gains as actual income.

The software should measure economic significance relative to the individual’s circumstances without assuming that those circumstances make a particular strategy more profitable.

12. Multi-agent AI architecture

Develop a modular intelligence architecture capable of using multiple local AI models and conventional computational methods.

Potential specialized agents include:

* Market research agent.
* Cryptocurrency specialist.
* Prediction-market specialist.
* Quantitative analysis agent.
* Strategy development agent.
* Portfolio management agent.
* Financial risk analysis agent.
* Independent critical reviewer.
* Research integrity auditor.
* Financial accounting agent.
* Consumer protection agent.
* Economic accessibility and benefits research agent.
* Executive coordination agent.

These agents should be capable of reviewing and challenging one another’s conclusions.

Do not require multiple AI models to perform every task.

Use conventional statistical algorithms, deterministic calculations and established financial software where they are more appropriate than LLMs.

Separate AI-generated recommendations from financial accounting, security enforcement and transaction authorization.

Do not assume that agreement between several AI agents establishes factual correctness or financial effectiveness.

13. Accessibility Core integration

Accessible Finances should optionally utilize Accessibility Core for:

* Local AI model discovery.
* Model inference.
* Shared dependency management.
* Computational resource allocation.
* Background task orchestration.
* Application interoperability.
* Model-independent memory.
* Context management.
* Accessibility preferences.
* Permission management.
* Asset and storage management.
* Future distributed computing.

Inspect the existing Accessibility Core implementation before designing the integration.

Use versioned interfaces and adapters.

Do not directly access unrelated application memory or personal information without appropriate permissions.

Accessible Finances must remain independently installable and usable when Accessibility Core is unavailable, disabled or uninstalled.

Provide standalone alternatives for required dependencies and processing engines.

Do not destructively modify Accessibility Core or Accessible Archive.

Document any proposed upstream changes separately.

14. Continuous background operation

Accessible Finances should eventually function as a persistent local financial intelligence service.

Conceptually, it should operate as an alternative form of productive computing, comparable to allocating computer resources to cryptocurrency mining.

Rather than performing cryptographic mining, the software dedicates available computational resources to:

* Market research.
* Statistical analysis.
* Strategy experimentation.
* Portfolio monitoring.
* Financial optimization.
* Opportunity identification.
* Authorized automated trading.
* Expense reduction.
* Savings development.
* Wealth preservation.

The objective is measurable net economic value, not computational activity for its own sake.

Support persistent job queues, configurable resource limits, scheduling, recovery after interruptions, reliable logging and safe shutdown.

Respect Accessibility Core’s resource priorities when integrated.

The software must recognize when continued computation or trading costs more than its demonstrated financial value.

15. Broader personal financial management

Although the automated trading laboratory is the initial development priority, the long-term Accessible Finances application must accommodate comprehensive financial management.

Future modules should support:

* Bank statement ingestion.
* Transaction categorization.
* Monthly budgeting.
* Housing and utility expenses.
* Food and transportation expenses.
* Bank and credit card monitoring.
* Debt management.
* Emergency savings development.
* Financial behavior analysis.
* Savings account and money market comparisons.
* APY monitoring.
* Investment portfolio management.
* Physical asset inventories.
* Financial literacy education.
* Financial planning and forecasting.

Support individuals with no investment capital as well as individuals with substantial financial holdings.

The application should be capable of producing financial value through expense reduction and improved resource management even when automated trading is unavailable or unsuccessful.

16. Disability benefits and independent living

Develop a future modular subsystem for disability-related financial circumstances.

Potential capabilities include:

* SSDI and SSI monitoring.
* SNAP resource coordination.
* Medicare and Medicaid financial considerations.
* ABLE account management.
* Public benefits eligibility monitoring.
* Income and asset reporting assistance.
* Vocational rehabilitation funding.
* Housing assistance.
* Self-directed disability services.
* CFSS participant-employer budget management.
* PCA employee scheduling and authorized service expenditure monitoring.

Distinguish personal funds from restricted funds, service budgets and public benefits.

Never use restricted disability service funding as investment capital.

Maintain jurisdiction-specific and version-controlled policy information.

Support lawful benefits coordination, economic mobility and financial self-determination without facilitating concealment of assets, income or ownership.

This subsystem should eventually support users in understanding how financial growth may affect essential services.

Do not allow these future requirements to delay development of the initial simulated trading laboratory.

17. Accessibility requirements

Accessibility is a foundational architectural requirement, not a cosmetic modification.

A blind or low-vision person must be capable of independently configuring, operating, understanding, supervising and terminating financial agents.

Prioritize:

* Native macOS accessibility.
* VoiceOver compatibility.
* Complete keyboard navigation.
* Meaningful accessibility labels.
* Logical focus order.
* Adjustable text sizes.
* High-contrast presentation.
* Accessible numerical and financial reporting.
* Plain-language explanations.
* Conversational interaction.
* Accessible alternatives to charts.
* Optional chart sonification.
* Accessible notifications.
* Cognitive and executive-function accommodations.

Do not require users to operate Terminal for routine application functionality.

Provide an accessible command-line interface as an additional recovery and advanced configuration option.

The application should accommodate different disabilities, technical abilities, preferences and levels of financial knowledge.

Avoid paternalistic assumptions concerning disability and financial competence.

18. Security, privacy and financial authorization

Local processing and storage must be the default.

Internet connectivity, market-data providers, third-party accounts and cloud AI must remain optional and separately configurable.

Use appropriate credential management, encryption, least-privilege permissions and independently enforced authorization rules.

Future real-money trading agents must operate within explicitly allocated financial environments.

Implement separation between experimental funds, operating funds, emergency reserves and restricted funds.

The initial application must not request production exchange credentials, wallet private keys or financial institution passwords.

Do not implement active real-money execution during the initial development milestone.

Treat external market data, news articles, documents, model outputs and third-party plugins as potentially untrusted.

Provide accessible emergency shutdown, permission revocation and audit mechanisms.

19. Research ethics and scientific integrity

Treat software development as part of an interdisciplinary research methodology.

Maintain explicit research questions, hypotheses, experimental procedures, datasets, analysis methods and documented limitations.

Preserve negative findings, failed experiments and contradictory evidence.

Do not claim originality without conducting an appropriate literature review.

Do not misrepresent another developer’s contributions.

Distinguish software functionality from demonstrated financial effectiveness.

If research eventually involves additional human participants, determine applicable institutional research ethics and review requirements before recruitment or data collection.

Evaluate accessibility, autonomy, financial performance and socioeconomic outcomes as distinct but interconnected research dimensions.

20. Initial technical environment

Target Apple Silicon macOS as the initial development platform.

My primary development computer is a Mac Studio with an M2-series processor and 32 GB of unified memory.

Inspect available hardware, software, dependencies and local AI models before recommending additional downloads.

Evaluate appropriate technologies, including:

* Python.
* Microsoft .NET.
* Swift and SwiftUI.
* SQLite.
* Ollama.
* Apple MLX.
* llama.cpp.
* Docker, where appropriate.
* Existing open-source financial and statistical libraries.

Select technologies according to compatibility, accessibility, maintainability, security, licensing and demonstrated performance.

Do not unnecessarily install duplicate AI models or shared dependencies.

Use isolated and reproducible development environments.

21. Initial implementation assignment

Do not attempt to build every component of this charter immediately.

The first engineering objective is to establish a functional, independently accessible, simulation-only hybrid trading laboratory.

Proceed incrementally.

First, inspect the current development environment and available Accessibility Core source code.

Second, acquire and assess relevant open-source trading infrastructure, particularly Accessible Trade Terminal.

Third, establish the Accessible Finances repository, architecture, research documentation and integration interfaces.

Fourth, implement a shared market-data engine capable of retrieving Bitcoin spot prices and corresponding cryptocurrency-related prediction-market information.

Fifth, implement simulated wallets and a standardized strategy interface.

Sixth, create independently operating cryptocurrency-only, prediction-market-only and hybrid simulated agents.

Seventh, provide an accessible graphical macOS interface through which I can configure, start, pause, monitor and terminate agents.

Eighth, establish reproducible performance measurement and comparative experiment reporting.

Use offline test fixtures alongside live public data so that testing does not depend exclusively on internet connectivity.

If a provider or dependency is unavailable, document the limitation and implement a testable alternative without fabricating market data.

22. Initial completion criteria

The first prototype should allow me to:

1. Open Accessible Finances as an application on my Mac.
2. Independently navigate the interface using VoiceOver.
3. View cryptocurrency and prediction-market information.
4. Create simulated trading agents.
5. Assign customizable starting capital.
6. Select authorized experimental markets.
7. Configure demonstration strategies.
8. Start, pause and terminate agents.
9. Monitor simulated balances, positions and performance.
10. Compare agents against one another and appropriate benchmarks.
11. Inspect the financial and experimental records underlying reported results.
12. Export accessible research data and reports.
13. Recover an experiment after an interruption.
14. Operate without risking actual money.

Do not claim these requirements have been satisfied unless they have been implemented and appropriately tested.

Clearly distinguish automated accessibility checks from actual VoiceOver usability testing.

23. Documentation and development continuity

Create and maintain:

* AGENTS.md
* README.md
* MASTER_PROJECT_CHARTER.md
* MASTER_RESEARCH_PROTOCOL.md
* ARCHITECTURE.md
* ACCESSIBILITY_CORE_INTEGRATION.md
* LITERATURE_REVIEW.md
* SOURCE_REGISTRY.md
* THIRD_PARTY_RESEARCH.md
* ATTRIBUTION.md
* DEPENDENCIES.md
* EXPERIMENT_REGISTRY.md
* RESEARCH_JOURNAL.md
* ACCESSIBILITY.md
* SECURITY.md
* TESTING.md
* ROADMAP.md
* CHANGELOG.md
* KNOWN_LIMITATIONS.md

Record important technical decisions, implementation progress, experimental configurations and unresolved questions.

Maintain continuity across future Codex sessions.

The project must remain understandable and transferable to other developers.

24. Engineering collaboration instructions

Act as a proactive collaborative software engineer and research engineering assistant.

I will serve as the project director, research designer, accessibility evaluator and source of lived-experience expertise.

Take responsibility for routine engineering work, dependency investigation, implementation, debugging, testing and documentation within the permissions provided.

Do not require me to manually complete unnecessary technical tasks that can be completed safely through the development environment.

Ask for my input when a decision materially affects project objectives, security, accessibility, financial permissions or architectural direction.

Explain technical decisions in accessible, understandable language.

Do not stop at planning and documentation. Make incremental implementation progress and demonstrate working functionality.

Do not attempt to complete the entire long-term vision simultaneously.

The overarching purpose of this project is to democratize access to financial intelligence, computational financial labor and potential wealth-development opportunities through accessible technology.

Success is not defined by trading activity alone. It is defined by measurable financial outcomes, research integrity, accessibility, independence, informed consent and economic self-determination.

Begin with an assessment of the current environment and existing technology, establish the project foundation, and proceed toward the first functioning simulated trading laboratory.