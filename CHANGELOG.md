# Changelog

## [1.72.3](https://github.com/rknightion/.github/compare/v1.72.2...v1.72.3) (2027-01-02)


### Miscellaneous

* **deps:** update ghcr.io/rknightion/assistant-sandbox-tools:main docker digest to 441e410 ([#951](https://github.com/rknightion/.github/issues/951)) ([81ba182](https://github.com/rknightion/.github/commit/81ba182774240f97c86f2e1c224c6f523781d207))

## [1.72.2](https://github.com/rknightion/.github/compare/v1.72.1...v1.72.2) (2027-01-02)


### Build & CI

* **deps:** update dependency jdx/arbitre to v3.3.0 ([#950](https://github.com/rknightion/.github/issues/950)) ([6be7133](https://github.com/rknightion/.github/commit/6be7133fa1a48478a1e4fee233f69840af8f48f9))
* **deps:** update zizmorcore/zizmor-action to v0.10.0 ([#949](https://github.com/rknightion/.github/issues/949)) ([3981fa5](https://github.com/rknightion/.github/commit/3981fa5c270209cff4cb0a3146c5b8a6ba0de819))


### Documentation

* **loop:** match the release arming rule to self-arm-automerge ([#947](https://github.com/rknightion/.github/issues/947)) ([c67362b](https://github.com/rknightion/.github/commit/c67362bfa9255ecbc1437fff32e0824fc1d20334))
* **vended:** align the pre-pr-review table with the review policy ([#948](https://github.com/rknightion/.github/issues/948)) ([bcf1d71](https://github.com/rknightion/.github/commit/bcf1d710e56808677297ab6e9e1201c393577f59))


### Miscellaneous

* **vended:** refresh the Orbit DESIGN.md ([#875](https://github.com/rknightion/.github/issues/875)) ([ce168ef](https://github.com/rknightion/.github/commit/ce168ef6a645e0d8a5b79ddb8fe19a30d546a0f5))
* **vended:** stop syncing synthkit-terraform ([#943](https://github.com/rknightion/.github/issues/943)) ([fd5c4f5](https://github.com/rknightion/.github/commit/fd5c4f5e3cd8998239e8677019ed8bafeadc9478))

## [1.72.1](https://github.com/rknightion/.github/compare/v1.72.0...v1.72.1) (2026-12-31)


### Bug Fixes

* **deps:** update dependency pymdown-extensions to v14.1 ([#938](https://github.com/rknightion/.github/issues/938)) ([99bc491](https://github.com/rknightion/.github/commit/99bc491c490a125e4efef954ed5b4abcf6908e1d))

## [1.72.0](https://github.com/rknightion/.github/compare/v1.71.0...v1.72.0) (2026-12-30)


### Features

* **changes:** record tested-tree miss reasons and accept matching test merges ([#936](https://github.com/rknightion/.github/issues/936)) ([7804456](https://github.com/rknightion/.github/commit/780445650ce5da42ec90f64532ec406f41480591))
* **test-timings:** record per-attempt results and flag likely flaky tests ([#933](https://github.com/rknightion/.github/issues/933)) ([20e62d1](https://github.com/rknightion/.github/commit/20e62d1b9a2deb99a74b6607772dfd239bf2fb04))


### Performance

* **workflows:** combine pr-metadata checkouts and merge secret scanners into one job ([#935](https://github.com/rknightion/.github/issues/935)) ([92460b9](https://github.com/rknightion/.github/commit/92460b97483be6e7ff2ca2779b056fe8e3efe4ae))

## [1.71.0](https://github.com/rknightion/.github/compare/v1.70.3...v1.71.0) (2026-12-30)


### Features

* **finalise-release:** list registry paths whose tag keeps its leading v ([#926](https://github.com/rknightion/.github/issues/926)) ([4623880](https://github.com/rknightion/.github/commit/4623880d02051a80c343069367c7314ee7bf0b99))

## [1.70.3](https://github.com/rknightion/.github/compare/v1.70.2...v1.70.3) (2026-12-30)


### Documentation

* record the measured 17-minute CI budget ([#924](https://github.com/rknightion/.github/issues/924)) ([8c51456](https://github.com/rknightion/.github/commit/8c51456511d03ae1a917cc91fc251191a106d562))

## [1.70.2](https://github.com/rknightion/.github/compare/v1.70.1...v1.70.2) (2026-12-30)


### Bug Fixes

* keep broker route failure messages consistent ([#920](https://github.com/rknightion/.github/issues/920)) ([63fa129](https://github.com/rknightion/.github/commit/63fa1291c4ad1714abb788187f1d61f788fd6bc5))


### Build & CI

* retire the majority audit and use declared owners for pin drift ([#922](https://github.com/rknightion/.github/issues/922)) ([507c255](https://github.com/rknightion/.github/commit/507c255d1314c638a9d3f6093d5b6f92bd62cf32))

## [1.70.1](https://github.com/rknightion/.github/compare/v1.70.0...v1.70.1) (2026-12-29)


### Bug Fixes

* **codeql:** include opted-in extensionless Python sources ([#917](https://github.com/rknightion/.github/issues/917)) ([c319d79](https://github.com/rknightion/.github/commit/c319d7969395a25a5d876ea03273ee1d477cd413))


### Miscellaneous

* **deps:** update ghcr.io/rknightion/assistant-sandbox-tools:main docker digest to 7c5294b ([#913](https://github.com/rknightion/.github/issues/913)) ([9154f30](https://github.com/rknightion/.github/commit/9154f300d076c69b59ceff99bac16386f58e7593))

## [1.70.0](https://github.com/rknightion/.github/compare/v1.69.13...v1.70.0) (2026-12-29)


### Features

* **ci:** add helm-validate concurrency-suffix, pre-baked scanner reuse, and packed dependency-review ([#894](https://github.com/rknightion/.github/issues/894)) ([282d48f](https://github.com/rknightion/.github/commit/282d48f82368c1d0b4061bd70ee54a65473a34ab))
* **ci:** switch actionlint reusable to arbitre 3.2.0 --profile correctness ([#898](https://github.com/rknightion/.github/issues/898)) ([054aab9](https://github.com/rknightion/.github/commit/054aab9b3d4fdd76d22bec35cfb71bc41e7efca1))


### Bug Fixes

* accept declared Ubuntu 26.04 runners in workflow policy ([#902](https://github.com/rknightion/.github/issues/902)) ([40764d5](https://github.com/rknightion/.github/commit/40764d5cc139553f2224ba1483c50930f6790914))
* align OpenBao request handling and session configuration ([#901](https://github.com/rknightion/.github/issues/901)) ([781189d](https://github.com/rknightion/.github/commit/781189d84bbfa7ea19c01e0f9710159bdeaf832c))
* **ci:** align Zizmor with the released action lock and remove unused helpers ([#911](https://github.com/rknightion/.github/issues/911)) ([17fbc95](https://github.com/rknightion/.github/commit/17fbc95797389ff6d599b2f439cb8c3e7e82e38f))
* isolate CodeQL scripts and refine release selection and lint scope ([#903](https://github.com/rknightion/.github/issues/903)) ([549ef1e](https://github.com/rknightion/.github/commit/549ef1ed917f7e2c3f14849756399196887eba59))
* isolate reusable workflow pushes from scheduled runs ([#904](https://github.com/rknightion/.github/issues/904)) ([a262539](https://github.com/rknightion/.github/commit/a262539cd70d9316f3755756bf0fcc4b1a66f830))
* pin the sandbox uv image to its multi-platform index ([#910](https://github.com/rknightion/.github/issues/910)) ([03f232d](https://github.com/rknightion/.github/commit/03f232dd5bee9c7fafd40b8aa0a32178e503bd15))
* **secret-scan:** correct 64-hex arm64 binary SHA-256 for betterleaks ([#895](https://github.com/rknightion/.github/issues/895)) ([73ef14b](https://github.com/rknightion/.github/commit/73ef14b65736e0ba9bceb728f7646817ba05acdc))
* **workflow-policy:** reject all arbitre ignore comment prefixes ([#899](https://github.com/rknightion/.github/issues/899)) ([88ac648](https://github.com/rknightion/.github/commit/88ac6486ab982c09c36d14169ac6c112ef61b19e))


### Build & CI

* **deps:** update dependency zizmor to v1.34.0 ([#908](https://github.com/rknightion/.github/issues/908)) ([1474370](https://github.com/rknightion/.github/commit/147437074693be70c9506ac35c137f9159a4c28d))
* **deps:** update ghcr.io/zizmorcore/zizmor docker tag to v1.34.0 ([#909](https://github.com/rknightion/.github/issues/909)) ([409c0d3](https://github.com/rknightion/.github/commit/409c0d38cded95fabdc5df019d79ac8868805995))
* release the hub once a day unless a security change is waiting ([#892](https://github.com/rknightion/.github/issues/892)) ([800c0c2](https://github.com/rknightion/.github/commit/800c0c27f8e68f4f13499065e897948a4ab110c9))


### Miscellaneous

* **deps:** update ghcr.io/rknightion/assistant-sandbox-tools:main docker digest to 7dc6d2a ([#900](https://github.com/rknightion/.github/issues/900)) ([a2d4f39](https://github.com/rknightion/.github/commit/a2d4f391231ae712ab19093928d920b8b1bf868c))

## [1.69.13](https://github.com/rknightion/.github/compare/v1.69.12...v1.69.13) (2026-12-28)


### Bug Fixes

* **zizmor:** stop a push cancelling the scan of another run on the same branch ([#889](https://github.com/rknightion/.github/issues/889)) ([f22c78e](https://github.com/rknightion/.github/commit/f22c78ea639da6b03411f469929d3f596b796848))


### Miscellaneous

* **deps:** update ghcr.io/rknightion/assistant-sandbox-tools:main docker digest to 51e5940 ([#886](https://github.com/rknightion/.github/issues/886)) ([5743b02](https://github.com/rknightion/.github/commit/5743b024a1bf5b71a7fe4eee41cbd9af54f6cbc0))

## [1.69.12](https://github.com/rknightion/.github/compare/v1.69.11...v1.69.12) (2026-12-28)


### Bug Fixes

* **container-publish:** lease the tracing token without subnet routes ([#884](https://github.com/rknightion/.github/issues/884)) ([a8feae7](https://github.com/rknightion/.github/commit/a8feae7e4831214663326de541dd552c8a2be1e0))

## [1.69.11](https://github.com/rknightion/.github/compare/v1.69.10...v1.69.11) (2026-12-28)


### Bug Fixes

* **actions:** join the tailnet without a repeated flag ([#882](https://github.com/rknightion/.github/issues/882)) ([b85e86c](https://github.com/rknightion/.github/commit/b85e86c69bfc9ffcb2c7fe17218340df95bab9ae))
* **container-publish:** lease the tracing token without subnet routes ([#880](https://github.com/rknightion/.github/issues/880)) ([ed1ed39](https://github.com/rknightion/.github/commit/ed1ed393c0d08593e551acda35e59717a48f2a74))


### Build & CI

* **deps:** update dependency opentofu/opentofu to v1.13.14 ([#881](https://github.com/rknightion/.github/issues/881)) ([e201c3b](https://github.com/rknightion/.github/commit/e201c3be9a434c20da6f1075bf9b5d0291cdbf7c))

## [1.69.10](https://github.com/rknightion/.github/compare/v1.69.9...v1.69.10) (2026-12-28)


### Bug Fixes

* **actions:** refuse tailnet subnet routes when joining ([#878](https://github.com/rknightion/.github/issues/878)) ([484f46e](https://github.com/rknightion/.github/commit/484f46e29078e9ea70a0d6a54bb2b839700e9384))

## [1.69.9](https://github.com/rknightion/.github/compare/v1.69.8...v1.69.9) (2026-12-28)


### Documentation

* explain workflow pins and link caller examples ([#871](https://github.com/rknightion/.github/issues/871)) ([eddcfd8](https://github.com/rknightion/.github/commit/eddcfd81741df8e5b02ede3c4ddde438181bfa0b))


### Miscellaneous

* **deps:** lock file maintenance ([#873](https://github.com/rknightion/.github/issues/873)) ([17b0f2c](https://github.com/rknightion/.github/commit/17b0f2ce2027ca06e591565af44e4da804865239))

## [1.69.8](https://github.com/rknightion/.github/compare/v1.69.7...v1.69.8) (2026-12-27)


### Build & CI

* **secret-scan:** isolate push runs in concurrency group ([#868](https://github.com/rknightion/.github/issues/868)) ([2213b3a](https://github.com/rknightion/.github/commit/2213b3a5b6559fc1f11118417bbfff2062d9811d))

## [1.69.7](https://github.com/rknightion/.github/compare/v1.69.6...v1.69.7) (2026-12-27)


### Bug Fixes

* **helm:** cache Kubernetes JSON schemas across kubeconform retries and runs ([#865](https://github.com/rknightion/.github/issues/865)) ([9f089ff](https://github.com/rknightion/.github/commit/9f089ff27f7e26dfebf8668b97ddbf35c4d4385c))

## [1.69.6](https://github.com/rknightion/.github/compare/v1.69.5...v1.69.6) (2026-12-27)


### Bug Fixes

* **zizmor:** retry transient errors when fetching lockfile ([#862](https://github.com/rknightion/.github/issues/862)) ([8369b49](https://github.com/rknightion/.github/commit/8369b4928f3fa2314959138fd402001fd3c079e0))

## [1.69.5](https://github.com/rknightion/.github/compare/v1.69.4...v1.69.5) (2026-12-27)


### Bug Fixes

* **arm-automerge:** dispatch release-please after GITHUB_TOKEN auto-merge ([#859](https://github.com/rknightion/.github/issues/859)) ([a52d67d](https://github.com/rknightion/.github/commit/a52d67dd1ccbea3dc13e3c3f8085f75a0e0c0695))

## [1.69.4](https://github.com/rknightion/.github/compare/v1.69.3...v1.69.4) (2026-12-27)


### Bug Fixes

* **deps:** update dependency pygments to v2.21.1 ([#757](https://github.com/rknightion/.github/issues/757)) ([5d86e95](https://github.com/rknightion/.github/commit/5d86e95ba0c528eed8921938329b655b01ab1358))

## [1.69.3](https://github.com/rknightion/.github/compare/v1.69.2...v1.69.3) (2026-12-27)


### Bug Fixes

* **deps:** update dependency markdown to v3.11.5 ([#790](https://github.com/rknightion/.github/issues/790)) ([cf4fcdb](https://github.com/rknightion/.github/commit/cf4fcdbae47c2d0cee8a14bc35ea67c701595cfc))

## [1.69.2](https://github.com/rknightion/.github/compare/v1.69.1...v1.69.2) (2026-12-27)


### Bug Fixes

* **privacy-sweep:** skip PNG IDAT pixel chunks while sweeping metadata and trailing bytes ([#854](https://github.com/rknightion/.github/issues/854)) ([d6892f0](https://github.com/rknightion/.github/commit/d6892f0c74e34e99acbca04f16ddd379195a7d75))


### Documentation

* **vend:** grant OpenBao permission set access before manifest enrolment ([#851](https://github.com/rknightion/.github/issues/851)) ([6dbd066](https://github.com/rknightion/.github/commit/6dbd066525cc147a6b72f3471fbaf4d92a91feb6))

## [1.69.1](https://github.com/rknightion/.github/compare/v1.69.0...v1.69.1) (2026-12-27)


### Bug Fixes

* **container-publish:** exclude pull request events from publish jobs ([#847](https://github.com/rknightion/.github/issues/847)) ([60bd809](https://github.com/rknightion/.github/commit/60bd80902649c284e147cce2473c63669fe784f6))


### Documentation

* pin Scorecard README snippet by SHA and list all reusable workflows ([#845](https://github.com/rknightion/.github/issues/845)) ([94b5f23](https://github.com/rknightion/.github/commit/94b5f23494c396f8c4263ebfe8c4b29bcd599341))

## [1.69.0](https://github.com/rknightion/.github/compare/v1.68.2...v1.69.0) (2026-12-27)


### Features

* **codeql:** support extra-paths-ignore input ([#842](https://github.com/rknightion/.github/issues/842)) ([a431ec2](https://github.com/rknightion/.github/commit/a431ec205742906b78d1c09a3ada75c456da58f4))

## [1.68.2](https://github.com/rknightion/.github/compare/v1.68.1...v1.68.2) (2026-12-27)


### Bug Fixes

* **codeql:** resolve extension rule metadata and fail on missing SARIF ([#840](https://github.com/rknightion/.github/issues/840)) ([147a713](https://github.com/rknightion/.github/commit/147a713e7bc60f64d57e3ebf48491667417f040e))
* **pr-metadata:** load privacy exempt.txt from base commit ([#829](https://github.com/rknightion/.github/issues/829)) ([833a53c](https://github.com/rknightion/.github/commit/833a53c33ef5d71b2b303d76d04d580a6c624cfa))


### Build & CI

* **container-publish:** recheck branch tag freshness before writing moving tags ([#836](https://github.com/rknightion/.github/issues/836)) ([a689bf7](https://github.com/rknightion/.github/commit/a689bf7454eb5fa9c9c7501682042f8c08c21e92))
* **helm-validate:** retry transient kubeconform schema downloads with cache ([#834](https://github.com/rknightion/.github/issues/834)) ([dc3c8c4](https://github.com/rknightion/.github/commit/dc3c8c4e64a5b75fe66b5ad3d24d114b8ab24f0f))

## [1.68.1](https://github.com/rknightion/.github/compare/v1.68.0...v1.68.1) (2026-12-26)


### Bug Fixes

* **binaries:** run pre-cmd with bash -eo pipefail so intermediate failures abort the step ([#824](https://github.com/rknightion/.github/issues/824)) ([5231d08](https://github.com/rknightion/.github/commit/5231d0809b4213983916684a1e3fab52760e1782))
* **container-publish:** fail closed when Helm chart digest is missing or malformed with signing enabled ([#827](https://github.com/rknightion/.github/issues/827)) ([2907409](https://github.com/rknightion/.github/commit/29074091131480bab41115c94495632ee0fbb4d2))
* **vend:** force-stage planned vended paths even when gitignored ([#822](https://github.com/rknightion/.github/issues/822)) ([6f41e33](https://github.com/rknightion/.github/commit/6f41e3387567d83c5770984aa6de29263682395f))

## [1.68.0](https://github.com/rknightion/.github/compare/v1.67.2...v1.68.0) (2026-12-26)


### Features

* support draft releases and finalisation across reusable release workflows ([#817](https://github.com/rknightion/.github/issues/817)) ([34b3d4d](https://github.com/rknightion/.github/commit/34b3d4dfa30353d9b119cacc1be69de27927909b))

## [1.67.2](https://github.com/rknightion/.github/compare/v1.67.1...v1.67.2) (2026-12-26)


### Bug Fixes

* tag published images with the tested commit ([#810](https://github.com/rknightion/.github/issues/810)) ([8dea437](https://github.com/rknightion/.github/commit/8dea4374554645af63c092748bd6db6105f16c78))

## [1.67.1](https://github.com/rknightion/.github/compare/v1.67.0...v1.67.1) (2026-12-26)


### Bug Fixes

* classify configured release updates consistently ([#809](https://github.com/rknightion/.github/issues/809)) ([d98ccf9](https://github.com/rknightion/.github/commit/d98ccf9856e0fb8afc35888338e8e4ed6d22da25))

## [1.67.0](https://github.com/rknightion/.github/compare/v1.66.0...v1.67.0) (2026-12-26)


### Features

* add an opt-in release tag policy to the container publisher ([#803](https://github.com/rknightion/.github/issues/803)) ([2a9955f](https://github.com/rknightion/.github/commit/2a9955f5794b385b3d4ada5e878ec24fdc16fa79))

## [1.66.0](https://github.com/rknightion/.github/compare/v1.65.3...v1.66.0) (2026-12-26)


### Features

* pin Helm for chart validation and publication ([#805](https://github.com/rknightion/.github/issues/805)) ([4a33768](https://github.com/rknightion/.github/commit/4a33768e24e4c7c26c9fa1ca9c1db04d20148107))


### Bug Fixes

* align vend reference checks and share dashboard verification ([#804](https://github.com/rknightion/.github/issues/804)) ([72f0d75](https://github.com/rknightion/.github/commit/72f0d75f6b9487b51ac391922f3288a73c966082))

## [1.65.3](https://github.com/rknightion/.github/compare/v1.65.2...v1.65.3) (2026-12-26)


### Bug Fixes

* support release app auto-merge and retry transient Weaver imports ([#796](https://github.com/rknightion/.github/issues/796)) ([a26ee70](https://github.com/rknightion/.github/commit/a26ee7010807b3c4a8a34b7d71a6ebba966f9c9b))

## [1.65.2](https://github.com/rknightion/.github/compare/v1.65.1...v1.65.2) (2026-12-26)


### Bug Fixes

* **auto-rc:** defer tagging when newer workflows have landed ([#795](https://github.com/rknightion/.github/issues/795)) ([1f814aa](https://github.com/rknightion/.github/commit/1f814aae9903a604768430a822b12799a36d4692))

## [1.65.1](https://github.com/rknightion/.github/compare/v1.65.0...v1.65.1) (2026-12-24)


### Miscellaneous

* **vended:** pin dzhng/skills 74c9eaaa05c4 ([#786](https://github.com/rknightion/.github/issues/786)) ([ad06732](https://github.com/rknightion/.github/commit/ad06732f41422b64326001ebbcf509994173aeca))
* **vended:** pin dzhng/skills eac0baf1a947 ([#789](https://github.com/rknightion/.github/issues/789)) ([2ef8d8b](https://github.com/rknightion/.github/commit/2ef8d8b52bc41143496471a717e63ba66eb79d72))

## [1.65.0](https://github.com/rknightion/.github/compare/v1.64.4...v1.65.0) (2026-12-24)


### Features

* **vended:** send the workflow policy to the BrewMDM control plane ([#783](https://github.com/rknightion/.github/issues/783)) ([48bc649](https://github.com/rknightion/.github/commit/48bc64913cf67c55d2c7eb8602f09ce43cf40075))

## [1.64.4](https://github.com/rknightion/.github/compare/v1.64.3...v1.64.4) (2026-12-24)


### Bug Fixes

* **workflow-policy:** run each self-test only when its own setup succeeded ([#779](https://github.com/rknightion/.github/issues/779)) ([e271f86](https://github.com/rknightion/.github/commit/e271f86bed18b9cc28cbe44433ebc502a5016773))

## [1.64.3](https://github.com/rknightion/.github/compare/v1.64.2...v1.64.3) (2026-12-23)


### Bug Fixes

* **workflow-policy:** judge a retargeted pull request again ([#776](https://github.com/rknightion/.github/issues/776)) ([83b62bd](https://github.com/rknightion/.github/commit/83b62bd43ea2a4f38af4e9b067d190c0fc1f9ae5))


### Miscellaneous

* **vended:** enrol openbao-plugin-secrets-cloudflare ([#774](https://github.com/rknightion/.github/issues/774)) ([d4405ff](https://github.com/rknightion/.github/commit/d4405ff8e4d7b638b33a41aab23919d297c4c05d))

## [1.64.2](https://github.com/rknightion/.github/compare/v1.64.1...v1.64.2) (2026-12-23)


### Bug Fixes

* **vend:** send the telemetry names page to the two exporters that lack it ([#771](https://github.com/rknightion/.github/issues/771)) ([e4ecaa9](https://github.com/rknightion/.github/commit/e4ecaa9742d6d6375d67c7ff15805aa3936d982f))

## [1.64.1](https://github.com/rknightion/.github/compare/v1.64.0...v1.64.1) (2026-12-23)


### Miscellaneous

* **vended:** turn on the workflow policy engine for six repositories ([#769](https://github.com/rknightion/.github/issues/769)) ([aa35443](https://github.com/rknightion/.github/commit/aa35443ef6c469ef1d4d4fc1e2883bbc0bc32f0c))

## [1.64.0](https://github.com/rknightion/.github/compare/v1.63.0...v1.64.0) (2026-12-23)


### Features

* **vend:** vend the trusted workflow policy engine ([#768](https://github.com/rknightion/.github/issues/768)) ([bc2815b](https://github.com/rknightion/.github/commit/bc2815b7a900d651d21c785fbcc740dd2b854b61))


### Build & CI

* **pr-metadata:** turn on repository hygiene here and tidy the vend list ([#758](https://github.com/rknightion/.github/issues/758)) ([58b791f](https://github.com/rknightion/.github/commit/58b791f660de0bed4047c8a2289717a573da512f))


### Documentation

* **vended:** format the page kind table for Prettier ([#767](https://github.com/rknightion/.github/issues/767)) ([43ae150](https://github.com/rknightion/.github/commit/43ae150aec39e78042ae49111ae2dec94494efae))

## [1.63.0](https://github.com/rknightion/.github/compare/v1.62.0...v1.63.0) (2026-12-23)


### Features

* **container-publish:** lease the build tracing token ([#762](https://github.com/rknightion/.github/issues/762)) ([e04215f](https://github.com/rknightion/.github/commit/e04215fb0c01a5f99f6e5ea20fc2e7da2db858c2))

## [1.62.0](https://github.com/rknightion/.github/compare/v1.61.0...v1.62.0) (2026-12-22)


### Features

* **bao-grafana:** export the OTLP endpoint and headers of a lease ([#760](https://github.com/rknightion/.github/issues/760)) ([096ed3b](https://github.com/rknightion/.github/commit/096ed3b6a0ee67e2d9452f0bdf733857ab6bd723))

## [1.61.0](https://github.com/rknightion/.github/compare/v1.60.0...v1.61.0) (2026-12-22)


### Features

* **docs-check:** check page kinds, links and settings pages in pull requests ([#744](https://github.com/rknightion/.github/issues/744)) ([6841387](https://github.com/rknightion/.github/commit/68413874d76bd1bb2d835a105de953b7e1b5bfa2))

## [1.60.0](https://github.com/rknightion/.github/compare/v1.59.0...v1.60.0) (2026-12-22)


### Features

* **vend:** accept a skill-level LICENSE and pin dzhng/skills 2902c019 ([#748](https://github.com/rknightion/.github/issues/748)) ([6972eca](https://github.com/rknightion/.github/commit/6972eca5d2a94d995ebe3a5a73f519242567eff5))


### Bug Fixes

* **actions:** keep -mod=readonly in setup-go and close the auto-rc tag race ([#750](https://github.com/rknightion/.github/issues/750)) ([97176bb](https://github.com/rknightion/.github/commit/97176bb5422ba1299b557698aa87c257df6acf8a))
* **container-publish:** rerun RUN layers once a day so OS package fixes arrive ([#752](https://github.com/rknightion/.github/issues/752)) ([5e6df6b](https://github.com/rknightion/.github/commit/5e6df6bd3f2804f4e81ab386c8773bd075534705))

## [1.59.0](https://github.com/rknightion/.github/compare/v1.58.0...v1.59.0) (2026-12-22)


### Features

* **pr-metadata:** block two weak test habits in added lines ([#741](https://github.com/rknightion/.github/issues/741)) ([20845f7](https://github.com/rknightion/.github/commit/20845f72fb3946368792140a387afb5bf1cce232))

## [1.58.0](https://github.com/rknightion/.github/compare/v1.57.0...v1.58.0) (2026-12-22)


### Features

* **actions:** add bao-grafana for short-lived Grafana tokens ([#746](https://github.com/rknightion/.github/issues/746)) ([f8fe54d](https://github.com/rknightion/.github/commit/f8fe54dec21e3a5e683e14a2b00b6c6dd87d05aa))
* **vended:** one set of names for what every exporter reports about itself ([#745](https://github.com/rknightion/.github/issues/745)) ([72781c5](https://github.com/rknightion/.github/commit/72781c5a26cfac5c3ac52919db3d5f13ec2ea210))

## [1.57.0](https://github.com/rknightion/.github/compare/v1.56.0...v1.57.0) (2026-12-22)


### Features

* **actions:** put the ten slowest tests in the job summary ([#740](https://github.com/rknightion/.github/issues/740)) ([f54a85e](https://github.com/rknightion/.github/commit/f54a85e920dff651beed129e7fc3943b673a89f6))
* **setup-go:** give the test job its own compile cache ([#742](https://github.com/rknightion/.github/issues/742)) ([9dd4a98](https://github.com/rknightion/.github/commit/9dd4a9831f3ef43dcd2618f931b479283ceda7eb))
* **vended:** say which skill to read and add four repo-conventions rules ([#739](https://github.com/rknightion/.github/issues/739)) ([e23fbae](https://github.com/rknightion/.github/commit/e23fbae4075c384e327f38710eb8bde91c7335ca))


### Build & CI

* **deps:** update dependency goreleaser/goreleaser to v2.20.7 ([#731](https://github.com/rknightion/.github/issues/731)) ([309bb25](https://github.com/rknightion/.github/commit/309bb2578414d5802f1cde1ac5f66185b58a7398))
* **deps:** update dependency opentofu/opentofu to v1.13.13 ([#723](https://github.com/rknightion/.github/issues/723)) ([5b7c437](https://github.com/rknightion/.github/commit/5b7c437ce9aa2646c144fa58d8bd74b1a76b70af))


### Miscellaneous

* **deps:** update ghcr.io/rknightion/assistant-sandbox-tools:main docker digest to a2ddbb6 ([#725](https://github.com/rknightion/.github/issues/725)) ([5809239](https://github.com/rknightion/.github/commit/58092396c7b297fd5b22da60ce5aa2f89ea9c7ba))

## [1.56.0](https://github.com/rknightion/.github/compare/v1.55.0...v1.56.0) (2026-12-22)


### Features

* **vended:** enrol openbao-plugin-secrets-grafana ([#720](https://github.com/rknightion/.github/issues/720)) ([4443a2a](https://github.com/rknightion/.github/commit/4443a2a9a3b64d1d22dc1c2e89384e62a761e637))

## [1.55.0](https://github.com/rknightion/.github/compare/v1.54.2...v1.55.0) (2026-12-22)


### Features

* **fleet:** enrol the trustheader repositories ([#718](https://github.com/rknightion/.github/issues/718)) ([d75405a](https://github.com/rknightion/.github/commit/d75405aa42e37c230d141308c58d7b1feb97f96e))

## [1.54.2](https://github.com/rknightion/.github/compare/v1.54.1...v1.54.2) (2026-12-22)


### Bug Fixes

* **ac-evidence:** exempt fork pull requests from acceptance evidence ([#713](https://github.com/rknightion/.github/issues/713)) ([cc5b89f](https://github.com/rknightion/.github/commit/cc5b89f509ff648d6d5fee03ef586c27babc2b1a))

## [1.54.1](https://github.com/rknightion/.github/compare/v1.54.0...v1.54.1) (2026-12-22)


### Bug Fixes

* **bao-secret:** mask the OpenBao host and resolved address before exporting the route ([#711](https://github.com/rknightion/.github/issues/711)) ([4560ee5](https://github.com/rknightion/.github/commit/4560ee52594db4b371483d81404509379fd0f609))


### Documentation

* allow SVG diagrams in the docs style guide ([#709](https://github.com/rknightion/.github/issues/709)) ([937b928](https://github.com/rknightion/.github/commit/937b928bfc0ee858d378b3fb791d03a7f198ea7f))

## [1.54.0](https://github.com/rknightion/.github/compare/v1.53.0...v1.54.0) (2026-12-22)


### Features

* **ac-evidence:** accept closing issues in listed repositories ([#707](https://github.com/rknightion/.github/issues/707)) ([f3d7f18](https://github.com/rknightion/.github/commit/f3d7f184cb5642bd5cca962b74e7567fcbe8f8d2))


### Miscellaneous

* **vended:** enrol the signing service and the iOS app ([#703](https://github.com/rknightion/.github/issues/703)) ([cdd1132](https://github.com/rknightion/.github/commit/cdd11320f6a6886cc1ab471d58e0e441bb7816d9))
* **vended:** stop syncing the replaced signing repository ([#706](https://github.com/rknightion/.github/issues/706)) ([76290a8](https://github.com/rknightion/.github/commit/76290a8f33d9ce9938005143ebdfc443654d366a))

## [1.53.0](https://github.com/rknightion/.github/compare/v1.52.4...v1.53.0) (2026-12-21)


### Features

* **changes:** report a push whose tree the merged pull request already tested ([#698](https://github.com/rknightion/.github/issues/698)) ([32bf4f2](https://github.com/rknightion/.github/commit/32bf4f299b26c1840e487e2f443c0736224b450a))
* **vended:** send the Orbit DESIGN.md to opted-in repositories ([#693](https://github.com/rknightion/.github/issues/693)) ([56bbec1](https://github.com/rknightion/.github/commit/56bbec18f46902d9b834171168aa3118f14a575c))
* **vended:** send the Orbit DESIGN.md to trustheader-website ([#695](https://github.com/rknightion/.github/issues/695)) ([65bb682](https://github.com/rknightion/.github/commit/65bb6824e8e1386a4321bc53988cb1f50e625696))


### Bug Fixes

* **vended:** commit DESIGN.md where the repository ignores it ([#694](https://github.com/rknightion/.github/issues/694)) ([ac75144](https://github.com/rknightion/.github/commit/ac751443978021c1e79adff399ef32f45cd2c92b))


### Build & CI

* **vended:** open a pull request when the Orbit DESIGN.md changes ([#696](https://github.com/rknightion/.github/issues/696)) ([9e772fd](https://github.com/rknightion/.github/commit/9e772fdfacb43ecbf09dc362dd319cacf82fc648))

## [1.52.4](https://github.com/rknightion/.github/compare/v1.52.3...v1.52.4) (2026-12-20)


### Miscellaneous

* **fleet:** align ha-addons release-tags, unit labels and Python vending ([#689](https://github.com/rknightion/.github/issues/689)) ([bf89bf1](https://github.com/rknightion/.github/commit/bf89bf1e551e1b1eb8dafad842e3e6c2b297384a))

## [1.52.3](https://github.com/rknightion/.github/compare/v1.52.2...v1.52.3) (2026-12-20)


### Bug Fixes

* **ghcr-cleanup:** cover legacy X.Y.Z-main dev charts and protect artifacthub.io ([#688](https://github.com/rknightion/.github/issues/688)) ([8821d9a](https://github.com/rknightion/.github/commit/8821d9a0c539dbd1bac440bda45c389aee3258d9))

## [1.52.2](https://github.com/rknightion/.github/compare/v1.52.1...v1.52.2) (2026-12-20)


### Bug Fixes

* **ghcr-cleanup:** align dev chart retention to 7 days and coordinate RC chart/image pruning ([#682](https://github.com/rknightion/.github/issues/682)) ([16e1b66](https://github.com/rknightion/.github/commit/16e1b66b5fcf544990fea4df24a25a2cfaad7216))

## [1.52.1](https://github.com/rknightion/.github/compare/v1.52.0...v1.52.1) (2026-12-20)


### Build & CI

* **deps:** update dependency casey/just to v1.60.0 ([#683](https://github.com/rknightion/.github/issues/683)) ([6b43d82](https://github.com/rknightion/.github/commit/6b43d8260b74ebd2422b1f9020cf7c4ac34ea89f))

## [1.52.0](https://github.com/rknightion/.github/compare/v1.51.1...v1.52.0) (2026-12-19)


### Features

* **actions:** add bao-cloudflare and bao-revoke composite actions ([#678](https://github.com/rknightion/.github/issues/678)) ([0864555](https://github.com/rknightion/.github/commit/08645550c4a57563b508bd910e60de02884ab165))

## [1.51.1](https://github.com/rknightion/.github/compare/v1.51.0...v1.51.1) (2026-12-18)


### Build & CI

* **deps:** update otel/weaver docker tag to v0.30.0 ([#676](https://github.com/rknightion/.github/issues/676)) ([fe818a6](https://github.com/rknightion/.github/commit/fe818a61ed95df09d100590c8627156d95cb9b8d))

## [1.51.0](https://github.com/rknightion/.github/compare/v1.50.6...v1.51.0) (2026-12-18)


### Features

* **ci:** run focused Go and Python tests against a pushed ref ([#673](https://github.com/rknightion/.github/issues/673)) ([e1fadc9](https://github.com/rknightion/.github/commit/e1fadc9934600257b7b467458f7afd29af0e697c))


### Build & CI

* **deps:** update googleapis/release-please-action action to v5.0.4 ([#669](https://github.com/rknightion/.github/issues/669)) ([8a6492d](https://github.com/rknightion/.github/commit/8a6492df5a2aff69ea91a1614eef57c32a5ba800))

## [1.50.6](https://github.com/rknightion/.github/compare/v1.50.5...v1.50.6) (2026-12-18)


### Build & CI

* **deps:** update dependency astral-sh/uv to v0.14.0 ([#666](https://github.com/rknightion/.github/issues/666)) ([a2bb8c7](https://github.com/rknightion/.github/commit/a2bb8c79e885f8537b4d8d7a7f167c195c6c089d))
* **deps:** update dependency opentofu/opentofu to v1.13.12 ([#663](https://github.com/rknightion/.github/issues/663)) ([0dd42c1](https://github.com/rknightion/.github/commit/0dd42c18123f5c39866858c3b41d0bf5d20e1f98))
* **deps:** update oras-project/setup-oras action to v2.0.5 ([#658](https://github.com/rknightion/.github/issues/658)) ([253db5e](https://github.com/rknightion/.github/commit/253db5ebd3560007902bdd6816af7672ae5f4764))


### Miscellaneous

* **deps:** update dependency ruff to v0.17.8 ([#665](https://github.com/rknightion/.github/issues/665)) ([c10a56d](https://github.com/rknightion/.github/commit/c10a56d05eaaa27d57d8e18d22eaccac406ecffd))
* **deps:** update dependency ty to v1.5.0 ([#659](https://github.com/rknightion/.github/issues/659)) ([e3396a8](https://github.com/rknightion/.github/commit/e3396a8138305c6c72ebe425ecab1944e4e6526d))
* **deps:** update ghcr.io/astral-sh/uv docker tag to v0.14.0 ([#667](https://github.com/rknightion/.github/issues/667)) ([45d1579](https://github.com/rknightion/.github/commit/45d157930bf1c2da17c252a154d593404669fe69))
* **deps:** update ghcr.io/rknightion/assistant-sandbox-tools:main docker digest to 1858503 ([#668](https://github.com/rknightion/.github/issues/668)) ([0e27905](https://github.com/rknightion/.github/commit/0e27905768b621154ad15cdb6b1127456771d91b))
* **deps:** update ghcr.io/rknightion/assistant-sandbox-tools:main docker digest to 7015c58 ([#664](https://github.com/rknightion/.github/issues/664)) ([dbf053f](https://github.com/rknightion/.github/commit/dbf053fa5c0945ece1b3a1392f2292e7e597eada))

## [1.50.5](https://github.com/rknightion/.github/compare/v1.50.4...v1.50.5) (2026-12-16)


### Build & CI

* **deps:** update dependency astral-sh/uv to v0.13.17 ([#655](https://github.com/rknightion/.github/issues/655)) ([0fc6244](https://github.com/rknightion/.github/commit/0fc6244e88778e987907ad9e6290793e18502452))
* **deps:** update dependency kubernetes/kubernetes to v1.38.0 ([#653](https://github.com/rknightion/.github/issues/653)) ([f184784](https://github.com/rknightion/.github/commit/f1847842927d67b3230d7447632fab68763838d4))


### Miscellaneous

* **deps:** update alpine:3.25 docker digest to deacde4 ([#648](https://github.com/rknightion/.github/issues/648)) ([c128327](https://github.com/rknightion/.github/commit/c128327fa78424d002f1a5846e29aae7f9d6498d))
* **deps:** update ghcr.io/astral-sh/uv docker tag to v0.13.17 ([#656](https://github.com/rknightion/.github/issues/656)) ([9f2a42f](https://github.com/rknightion/.github/commit/9f2a42f8a693facc68715322798f98fc5a15e8c2))
* **deps:** update ghcr.io/rknightion/assistant-sandbox-tools:main docker digest to 312c5bc ([#652](https://github.com/rknightion/.github/issues/652)) ([f3d7f1a](https://github.com/rknightion/.github/commit/f3d7f1a36120c28cb0ecf921325d11a0d557d050))
* **deps:** update ghcr.io/rknightion/assistant-sandbox-tools:main docker digest to 979252e ([#654](https://github.com/rknightion/.github/issues/654)) ([906787a](https://github.com/rknightion/.github/commit/906787aee1db8ff1d6a2a42b7789da0d837b17ab))
* **deps:** update ghcr.io/rknightion/assistant-sandbox-tools:main docker digest to d77aabe ([#657](https://github.com/rknightion/.github/issues/657)) ([690ad76](https://github.com/rknightion/.github/commit/690ad760757c3ade1225fa2d536fe6353d2c0339))

## [1.50.4](https://github.com/rknightion/.github/compare/v1.50.3...v1.50.4) (2026-12-16)


### Build & CI

* **deps:** update dependency astral-sh/uv to v0.13.16 ([#645](https://github.com/rknightion/.github/issues/645)) ([f14fdae](https://github.com/rknightion/.github/commit/f14fdae7d44b76d0b3510d8fba61ac2bfea32b68))


### Miscellaneous

* **deps:** update alpine:3.25 docker digest to 5cae533 ([#642](https://github.com/rknightion/.github/issues/642)) ([c0c6825](https://github.com/rknightion/.github/commit/c0c6825a0de1411c0585938497972aeeb32b63b6))
* **deps:** update ghcr.io/astral-sh/uv docker tag to v0.13.16 ([#646](https://github.com/rknightion/.github/issues/646)) ([9f89f0a](https://github.com/rknightion/.github/commit/9f89f0a56e1fbbf3093c789536408e8d45492007))
* **deps:** update ghcr.io/rknightion/assistant-sandbox-tools:main docker digest to 141b0ef ([#647](https://github.com/rknightion/.github/issues/647)) ([5e5db97](https://github.com/rknightion/.github/commit/5e5db97a7831dc44f1fa35907ad900a3a9ca5493))
* **deps:** update ghcr.io/rknightion/assistant-sandbox-tools:main docker digest to 8c4e0b8 ([#644](https://github.com/rknightion/.github/issues/644)) ([c3c62f5](https://github.com/rknightion/.github/commit/c3c62f57e7ef66d8a3f8a915c2f8d58edcce3313))

## [1.50.3](https://github.com/rknightion/.github/compare/v1.50.2...v1.50.3) (2026-12-15)


### Bug Fixes

* **vend:** slim shared guidance and require proof of behaviour ([#639](https://github.com/rknightion/.github/issues/639)) ([7629301](https://github.com/rknightion/.github/commit/7629301ea44154ea4acfb4b76868707023b85658))


### Miscellaneous

* **deps:** update ghcr.io/rknightion/assistant-sandbox-tools:main docker digest to 2483b02 ([#488](https://github.com/rknightion/.github/issues/488)) ([87a2078](https://github.com/rknightion/.github/commit/87a2078c12048d226291614e36448f73b01d65b1))
* **renovate:** leave frozen vend fixtures alone ([#635](https://github.com/rknightion/.github/issues/635)) ([04d05a4](https://github.com/rknightion/.github/commit/04d05a4702e0a56e9894fe8fd2df524f99439c9f))

## [1.50.2](https://github.com/rknightion/.github/compare/v1.50.1...v1.50.2) (2026-12-14)


### Build & CI

* **deps:** update github/codeql-action action to v4.39.7 ([#630](https://github.com/rknightion/.github/issues/630)) ([d0e4c39](https://github.com/rknightion/.github/commit/d0e4c394a4cf15f088cd7426277863340a9000a5))
* **deps:** update googleapis/release-please-action action to v5.0.3 ([#631](https://github.com/rknightion/.github/issues/631)) ([718dc0e](https://github.com/rknightion/.github/commit/718dc0e840ad1ea7775e1c88f5d93628c9a9290c))

## [1.50.1](https://github.com/rknightion/.github/compare/v1.50.0...v1.50.1) (2026-12-13)


### Build & CI

* rerun the hub metadata check on body edits and ready for review ([#625](https://github.com/rknightion/.github/issues/625)) ([8b7a3a8](https://github.com/rknightion/.github/commit/8b7a3a812d5f4e4d2ab3f13a08f2c789505864b5))


### Documentation

* **auto-rc:** say which tag form the image-ref pull hint names ([#629](https://github.com/rknightion/.github/issues/629)) ([73a78e0](https://github.com/rknightion/.github/commit/73a78e07a1ce15dafcadefaa4a5b1658fa6b7e46))

## [1.50.0](https://github.com/rknightion/.github/compare/v1.49.1...v1.50.0) (2026-12-12)


### Features

* **vended:** enrol rknightion/1password2otel ([#621](https://github.com/rknightion/.github/issues/621)) ([db101ab](https://github.com/rknightion/.github/commit/db101ab60fda0db22994e6da9ef5ba20d5f6a38b))

## [1.49.1](https://github.com/rknightion/.github/compare/v1.49.0...v1.49.1) (2026-12-12)


### Build & CI

* **deps:** update dependency astral-sh/uv to v0.13.15 ([#617](https://github.com/rknightion/.github/issues/617)) ([c64820c](https://github.com/rknightion/.github/commit/c64820cac63b4996c0c22f4b6f66517dddaa874e))


### Miscellaneous

* **deps:** update ghcr.io/astral-sh/uv docker tag to v0.13.15 ([#618](https://github.com/rknightion/.github/issues/618)) ([6bc1939](https://github.com/rknightion/.github/commit/6bc1939950fc67058ba6b678d8c3479f0529212b))
* **vended:** enrol rknightion/hcp2otel ([#613](https://github.com/rknightion/.github/issues/613)) ([0def378](https://github.com/rknightion/.github/commit/0def378d9eb20c62300562cbaac196720f4f1f6b))

## [1.49.0](https://github.com/rknightion/.github/compare/v1.48.3...v1.49.0) (2026-12-12)


### Features

* **ac-evidence:** accept standalone Refs lines under enforce-all-prs ([#611](https://github.com/rknightion/.github/issues/611)) ([f57b9ab](https://github.com/rknightion/.github/commit/f57b9ab40c37d89742208741a5bb2316e6ae979d))

## [1.48.3](https://github.com/rknightion/.github/compare/v1.48.2...v1.48.3) (2026-12-10)


### Miscellaneous

* **deps:** update dependency ty to v1.4.0 ([#607](https://github.com/rknightion/.github/issues/607)) ([071f8c9](https://github.com/rknightion/.github/commit/071f8c954b9fb5127b08fd4f5fa69b17dc565115))

## [1.48.2](https://github.com/rknightion/.github/compare/v1.48.1...v1.48.2) (2026-12-10)


### Bug Fixes

* **vend:** skip archived repositories and drop agentic-journal-v2 ([#604](https://github.com/rknightion/.github/issues/604)) ([a1f7d7c](https://github.com/rknightion/.github/commit/a1f7d7cae68c8097aa01888f296438f46b607605))


### Build & CI

* **deps:** update dependency astral-sh/uv to v0.13.14 ([#602](https://github.com/rknightion/.github/issues/602)) ([add2162](https://github.com/rknightion/.github/commit/add216290fa6d4f7bb9aa55c04040afa20600091))
* **deps:** update dependency goreleaser/goreleaser to v2.20.6 ([#597](https://github.com/rknightion/.github/issues/597)) ([ca086e7](https://github.com/rknightion/.github/commit/ca086e7a554d294f786d8db4629c37ccd771f15a))


### Miscellaneous

* **deps:** update dependency ruff to v0.17.7 ([#603](https://github.com/rknightion/.github/issues/603)) ([a979d50](https://github.com/rknightion/.github/commit/a979d50bd411feda8df17cdf08fa24f389458cae))
* **deps:** update ghcr.io/astral-sh/uv docker tag to v0.13.14 ([#601](https://github.com/rknightion/.github/issues/601)) ([2f775cb](https://github.com/rknightion/.github/commit/2f775cb9d0b32ea2e88190678ced926bfeabd63f))

## [1.48.1](https://github.com/rknightion/.github/compare/v1.48.0...v1.48.1) (2026-12-10)


### Build & CI

* **deps:** update googleapis/release-please-action action to v5.0.2 ([#594](https://github.com/rknightion/.github/issues/594)) ([0b961d5](https://github.com/rknightion/.github/commit/0b961d5450822ea98495151307fabbac0551bd45))
* hub workflows are started by homelab-jobs, not GitHub cron ([#596](https://github.com/rknightion/.github/issues/596)) ([f917846](https://github.com/rknightion/.github/commit/f9178466757e24187dac0f5a8527d9953df7fc98))

## [1.48.0](https://github.com/rknightion/.github/compare/v1.47.1...v1.48.0) (2026-12-09)


### Features

* **vended:** vend the fleet docs style guide ([#591](https://github.com/rknightion/.github/issues/591)) ([9bd0c68](https://github.com/rknightion/.github/commit/9bd0c68ef7aa2d55bf9f3a2a701257d6412f28f2))


### Miscellaneous

* **vended:** retire deleted rknightion/openai2otel from manifest and fleet config ([#587](https://github.com/rknightion/.github/issues/587)) ([1b487b4](https://github.com/rknightion/.github/commit/1b487b49063416f76e7f9eaf9e893c5201555f91))

## [1.47.1](https://github.com/rknightion/.github/compare/v1.47.0...v1.47.1) (2026-12-09)


### Bug Fixes

* **vend:** tighten workflow closing-keyword and config-bound test guidance ([#586](https://github.com/rknightion/.github/issues/586)) ([6d48dad](https://github.com/rknightion/.github/commit/6d48dadccd7b6c71c1bc2eba3888ba0558f06950))


### Build & CI

* **deps:** update dependency kubernetes/kubernetes to v1.37.4 ([#582](https://github.com/rknightion/.github/issues/582)) ([98841cd](https://github.com/rknightion/.github/commit/98841cd85ffb35e16be70df0a38682758a4f7e8a))
* **deps:** update dependency python to v3.15.3 ([#583](https://github.com/rknightion/.github/issues/583)) ([8c49486](https://github.com/rknightion/.github/commit/8c49486db37d4e2f8816d529668023bc5eb480fc))
* **deps:** update github/codeql-action action to v4.39.6 ([#585](https://github.com/rknightion/.github/issues/585)) ([4d65402](https://github.com/rknightion/.github/commit/4d6540209f1e75164aa2523b7828b62846c948e8))
* **deps:** update googleapis/release-please-action action to v5.0.1 ([#580](https://github.com/rknightion/.github/issues/580)) ([6e5737f](https://github.com/rknightion/.github/commit/6e5737f33975b06e808c8b292b93e2052cb05fa1))


### Miscellaneous

* **vend:** drop archived hub entry from vended/manifest.json ([#576](https://github.com/rknightion/.github/issues/576)) ([c840f29](https://github.com/rknightion/.github/commit/c840f29c140d8472c0ab33cdc534180872056561))
* **vended:** remove retired m7kni/ci-tools from manifest ([#581](https://github.com/rknightion/.github/issues/581)) ([24b77fd](https://github.com/rknightion/.github/commit/24b77fd2dcdce64671b3fd9a9d0fb556fe981da6))
* **vend:** remove retired dsreview reference from skill checks ([#584](https://github.com/rknightion/.github/issues/584)) ([d98f879](https://github.com/rknightion/.github/commit/d98f87996859896e64d4f5b9baac9b636703d5ef))

## [1.47.0](https://github.com/rknightion/.github/compare/v1.46.0...v1.47.0) (2026-12-08)


### Features

* **standards:** publish shared digest-pinned Go OTel Weaver template ([#567](https://github.com/rknightion/.github/issues/567)) ([2b085a8](https://github.com/rknightion/.github/commit/2b085a8b4475bc9264d9da7d2e66676e531b0072))


### Miscellaneous

* **vended:** enrol rknightion/dispatcharr2otel ([#568](https://github.com/rknightion/.github/issues/568)) ([be63c99](https://github.com/rknightion/.github/commit/be63c993d7b67f0bcca5e9a4e63fc70bfb464743))

## [1.46.0](https://github.com/rknightion/.github/compare/v1.45.3...v1.46.0) (2026-12-08)


### Features

* **pr-metadata:** enforce Review line, workflow Closes ban and opt-in repo hygiene ([#570](https://github.com/rknightion/.github/issues/570)) ([015d899](https://github.com/rknightion/.github/commit/015d899062ee339da1632ca79b665d3590790f13))

## [1.45.3](https://github.com/rknightion/.github/compare/v1.45.2...v1.45.3) (2026-12-08)


### Build & CI

* **deps:** update dependency go to v1.27.5 ([#562](https://github.com/rknightion/.github/issues/562)) ([a274a08](https://github.com/rknightion/.github/commit/a274a08b3a544a97a31ca565b2fa751a94b68199))


### Miscellaneous

* **deps:** update dependency ty to v1.3.0 ([#558](https://github.com/rknightion/.github/issues/558)) ([b7362b0](https://github.com/rknightion/.github/commit/b7362b0969a610e0dd09f8b22862f28fa1680f0c))

## [1.45.2](https://github.com/rknightion/.github/compare/v1.45.1...v1.45.2) (2026-12-07)


### Build & CI

* **deps:** update dependency helm/helm to v4.3.3 ([#556](https://github.com/rknightion/.github/issues/556)) ([dd6dfe0](https://github.com/rknightion/.github/commit/dd6dfe038cbdcc5ee21b33f6cc2272e38dddba36))

## [1.45.1](https://github.com/rknightion/.github/compare/v1.45.0...v1.45.1) (2026-12-06)


### Build & CI

* **deps:** update dependency goreleaser/goreleaser to v2.20.5 ([#550](https://github.com/rknightion/.github/issues/550)) ([a29221e](https://github.com/rknightion/.github/commit/a29221e347d6c2d6fe05545de27bba35ac4a7d45))
* **deps:** update dependency ubuntu to v26 ([#517](https://github.com/rknightion/.github/issues/517)) ([52ac253](https://github.com/rknightion/.github/commit/52ac253cd86372e521fadc374b6337f15be698c6))

## [1.45.0](https://github.com/rknightion/.github/compare/v1.44.0...v1.45.0) (2026-12-06)


### Features

* **container-publish:** opt in to the light Trivy scan on every platform ([#547](https://github.com/rknightion/.github/issues/547)) ([c29e45b](https://github.com/rknightion/.github/commit/c29e45bf80175988e226d6871bc90175a7f87b5d))


### Documentation

* **python:** document avoiding exact == pins in [tool.uv] required-version ([#544](https://github.com/rknightion/.github/issues/544)) ([01d409b](https://github.com/rknightion/.github/commit/01d409b9fece409bf19b642f630f3cfd3b71b889))

## [1.44.0](https://github.com/rknightion/.github/compare/v1.43.0...v1.44.0) (2026-12-05)


### Features

* support trufflehog_exclude_detectors in secret-scan workflow ([#539](https://github.com/rknightion/.github/issues/539)) ([c03472e](https://github.com/rknightion/.github/commit/c03472e3ed110c20c4c4bb122264c7ccd72aadf3))

## [1.43.0](https://github.com/rknightion/.github/compare/v1.42.6...v1.43.0) (2026-12-05)


### Features

* add reusable secret-scan workflow ([#535](https://github.com/rknightion/.github/issues/535)) ([37f5999](https://github.com/rknightion/.github/commit/37f59996481ddf71715b3c9f0dddd01bd286447c))

## [1.42.6](https://github.com/rknightion/.github/compare/v1.42.5...v1.42.6) (2026-12-05)


### Miscellaneous

* retire the Backlog freeze check and the aligner's Backlog default ([#533](https://github.com/rknightion/.github/issues/533)) ([4d70672](https://github.com/rknightion/.github/commit/4d70672d4592b5ccd82c27bc2b17c2e07a4f4722))

## [1.42.5](https://github.com/rknightion/.github/compare/v1.42.4...v1.42.5) (2026-12-05)


### Bug Fixes

* **privacy:** reject lone carriage returns in allow.txt ([#530](https://github.com/rknightion/.github/issues/530)) ([df832f4](https://github.com/rknightion/.github/commit/df832f4f342f98aaa36197fda10c6f42055b6a51))


### Build & CI

* **deps:** update dependency astral-sh/uv to v0.13.13 ([#526](https://github.com/rknightion/.github/issues/526)) ([0bd8bd5](https://github.com/rknightion/.github/commit/0bd8bd5c58d19556dc930eeebe6f1fbcf096e8fc))


### Miscellaneous

* **deps:** update dependency ty to v1.2.0 ([#529](https://github.com/rknightion/.github/issues/529)) ([0d98df9](https://github.com/rknightion/.github/commit/0d98df985a03f192a6269b763e30e1e3c79a0b9e))
* **orca:** add orca.yaml and .worktreeinclude for worktree setup ([#528](https://github.com/rknightion/.github/issues/528)) ([653dd4f](https://github.com/rknightion/.github/commit/653dd4fe0a92da5a55b2db00eb485ca0f17086cd))

## [1.42.4](https://github.com/rknightion/.github/compare/v1.42.3...v1.42.4) (2026-12-04)


### Build & CI

* add docs_only classification, opt-in actionlint skip, and drop ready_for_review ([#521](https://github.com/rknightion/.github/issues/521)) ([ff4a377](https://github.com/rknightion/.github/commit/ff4a3775931fb3cd48bf5aad4cb46decb1b77b18))


### Miscellaneous

* **deps:** update ghcr.io/astral-sh/uv docker tag to v0.13.13 ([#522](https://github.com/rknightion/.github/issues/522)) ([ad4646a](https://github.com/rknightion/.github/commit/ad4646a222b4245254f9f2f897552081d436ea17))

## [1.42.3](https://github.com/rknightion/.github/compare/v1.42.2...v1.42.3) (2026-12-04)


### Build & CI

* adopt locked Python tooling in the hub ([#514](https://github.com/rknightion/.github/issues/514)) ([ba92225](https://github.com/rknightion/.github/commit/ba922250b6305bd76a9e2dd89fe4144515b22ea0))
* **deps:** update astral-sh/setup-uv action to v10.4.2 ([#508](https://github.com/rknightion/.github/issues/508)) ([d4f30c6](https://github.com/rknightion/.github/commit/d4f30c6c2f325734d62c8e94f0de6e66b696bf7d))
* **deps:** update dependency goreleaser/goreleaser to v2.20.4 ([#519](https://github.com/rknightion/.github/issues/519)) ([2c36f8e](https://github.com/rknightion/.github/commit/2c36f8ee4cb712c222d53c7ca007dcc03df70630))
* label automation-filed issues needs-triage ([#507](https://github.com/rknightion/.github/issues/507)) ([46b13ea](https://github.com/rknightion/.github/commit/46b13ea0b1b9be0db4c9d532f9e73afdc526de69))


### Miscellaneous

* **deps:** update alpine docker tag to v3.25 ([#520](https://github.com/rknightion/.github/issues/520)) ([bd0be1c](https://github.com/rknightion/.github/commit/bd0be1c8af4b4c69af2250f70f6ed57827ac087f))
* **deps:** update dependency ty to v1.1.0 ([#516](https://github.com/rknightion/.github/issues/516)) ([9655630](https://github.com/rknightion/.github/commit/9655630ea2d3b05ef879346bdcd81c368f7cd3af))
* **fleet:** remove retired enrollment ([#513](https://github.com/rknightion/.github/issues/513)) ([cd68e4d](https://github.com/rknightion/.github/commit/cd68e4de5df32b95806bbc334f1761a4a22cce9f))
* **python:** format hub python sources ([#509](https://github.com/rknightion/.github/issues/509)) ([1a2aa38](https://github.com/rknightion/.github/commit/1a2aa388ef05a54ed9ad7f862b6a4988432fa347))
* **vend:** enrol cardiscope in the contributor kit ([#518](https://github.com/rknightion/.github/issues/518)) ([543d6c9](https://github.com/rknightion/.github/commit/543d6c945b5601d6c8985d92f57f6df9cf158ab3))
* **vend:** enrol mq exporter distribution in the python standard ([#512](https://github.com/rknightion/.github/issues/512)) ([e1a99c3](https://github.com/rknightion/.github/commit/e1a99c32abe75bf25b601bcb60304e9dd9cee7a0))
* **vend:** enrol six verified Python consumers ([#500](https://github.com/rknightion/.github/issues/500)) ([68c3a66](https://github.com/rknightion/.github/commit/68c3a66da1deb0c97e75c1d4536895f4cd871850))
* **vend:** enrol the site in the Python standard ([#515](https://github.com/rknightion/.github/issues/515)) ([4930da1](https://github.com/rknightion/.github/commit/4930da184efd3194a192b9567ce771c239732f82))

## [1.42.2](https://github.com/rknightion/.github/compare/v1.42.1...v1.42.2) (2026-12-03)


### Bug Fixes

* **vend:** make the pull request template Prettier-compatible ([#498](https://github.com/rknightion/.github/issues/498)) ([fa44cca](https://github.com/rknightion/.github/commit/fa44ccae2403b20be47de1ad1a4739b0317abc17))

## [1.42.1](https://github.com/rknightion/.github/compare/v1.42.0...v1.42.1) (2026-12-03)


### Miscellaneous

* **vend:** enrol the first two verified Python canaries ([#490](https://github.com/rknightion/.github/issues/490)) ([9cbab96](https://github.com/rknightion/.github/commit/9cbab96dea942b937df78a54b1ef12fc92bba85a))
* **vend:** enrol the verified Poly Lens Python canary ([#493](https://github.com/rknightion/.github/issues/493)) ([e8b3bca](https://github.com/rknightion/.github/commit/e8b3bca48185d4f93678d4124fe1a7d1d1212e1b))
* **vend:** enrol the verified Sagemcom Python pilot ([#492](https://github.com/rknightion/.github/issues/492)) ([2b3258e](https://github.com/rknightion/.github/commit/2b3258e03f81b87077705b70816c4508668234a7))

## [1.42.0](https://github.com/rknightion/.github/compare/v1.41.4...v1.42.0) (2026-12-02)


### Features

* **python:** publish the shared Python gate contract ([#477](https://github.com/rknightion/.github/issues/477)) ([b569573](https://github.com/rknightion/.github/commit/b56957307551c29a66cc71b619b3b2a6a526e565))

## [1.41.4](https://github.com/rknightion/.github/compare/v1.41.3...v1.41.4) (2026-12-02)


### Bug Fixes

* **vend:** adopt the original Grafana Dockerfile on first sync ([#481](https://github.com/rknightion/.github/issues/481)) ([fb1c8b5](https://github.com/rknightion/.github/commit/fb1c8b5b12a0c233c23cd1e030044c7270f4cdc7))

## [1.41.3](https://github.com/rknightion/.github/compare/v1.41.2...v1.41.3) (2026-12-02)


### Bug Fixes

* **vend:** remove retired repositories from the fleet plan ([#479](https://github.com/rknightion/.github/issues/479)) ([ad42100](https://github.com/rknightion/.github/commit/ad421004640898295622ff57d20ad645c995a0f6))


### Build & CI

* **deps:** update dependency hashicorp/terraform to v1.17.3 ([#482](https://github.com/rknightion/.github/issues/482)) ([131a850](https://github.com/rknightion/.github/commit/131a850888474b5faa640b9d2c64b97015c559c6))

## [1.41.2](https://github.com/rknightion/.github/compare/v1.41.1...v1.41.2) (2026-12-02)


### Bug Fixes

* **vend:** reject invalid enrolment before sync ([#471](https://github.com/rknightion/.github/issues/471)) ([4ae9537](https://github.com/rknightion/.github/commit/4ae953764fd57b64211c3f070bdb5a807880c61f))
* **vend:** tolerate disabled repository auto-merge ([#470](https://github.com/rknightion/.github/issues/470)) ([6bfa6e9](https://github.com/rknightion/.github/commit/6bfa6e931b5c50650aaf659e106dd8126e19a3c7))

## [1.41.1](https://github.com/rknightion/.github/compare/v1.41.0...v1.41.1) (2026-12-02)


### Bug Fixes

* resync skills after upstream layout split ([#466](https://github.com/rknightion/.github/issues/466)) ([65649da](https://github.com/rknightion/.github/commit/65649da318d6f188d75b6d20cecd3b3d34046d04))

## [1.41.0](https://github.com/rknightion/.github/compare/v1.40.1...v1.41.0) (2026-12-02)


### Features

* **privacy-sweep:** let a repository exempt one vendored public file ([#462](https://github.com/rknightion/.github/issues/462)) ([28bdd49](https://github.com/rknightion/.github/commit/28bdd491afa7dcfdc9ee5315efa61ebddcb16326))


### Build & CI

* **deps:** update actions/setup-node action to v7.2.0 ([#460](https://github.com/rknightion/.github/issues/460)) ([9cd6530](https://github.com/rknightion/.github/commit/9cd6530efe57d411128ee442d718fa70b07bae64))

## [1.40.1](https://github.com/rknightion/.github/compare/v1.40.0...v1.40.1) (2026-12-02)


### Build & CI

* **deps:** update dependency ubuntu to v26 ([#432](https://github.com/rknightion/.github/issues/432)) ([d770fa6](https://github.com/rknightion/.github/commit/d770fa6b8bb30810eb371c7d8b36d347974be043))


### Miscellaneous

* **deps:** update ghcr.io/astral-sh/uv docker tag to v0.13.11 ([#456](https://github.com/rknightion/.github/issues/456)) ([75de94d](https://github.com/rknightion/.github/commit/75de94dff600271d10cc0e6540938a12bd807ae4))
* **deps:** update ghcr.io/astral-sh/uv docker tag to v0.13.12 ([#458](https://github.com/rknightion/.github/issues/458)) ([566f567](https://github.com/rknightion/.github/commit/566f567a02a423a8a16cb192a88df412fe59edb9))
* **deps:** update ghcr.io/rknightion/assistant-sandbox-tools:main docker digest to b9e305f ([#457](https://github.com/rknightion/.github/issues/457)) ([10e1c75](https://github.com/rknightion/.github/commit/10e1c75a329d17286c3d751b0dca4c2e3df1dec8))
* **deps:** update ghcr.io/rknightion/assistant-sandbox-tools:main docker digest to c9dc45a ([#459](https://github.com/rknightion/.github/issues/459)) ([89b63a9](https://github.com/rknightion/.github/commit/89b63a9d0ec7a78d2534fdec822f047f230c56b8))

## [1.40.0](https://github.com/rknightion/.github/compare/v1.39.0...v1.40.0) (2026-11-30)


### Features

* **bao-secret:** verify role fixture denial in process ([#451](https://github.com/rknightion/.github/issues/451)) ([128055b](https://github.com/rknightion/.github/commit/128055b2d6999decf5999110434d0cc6baf2ebd9))


### Build & CI

* **deps:** update dependency opentofu/opentofu to v1.13.11 ([#447](https://github.com/rknightion/.github/issues/447)) ([f7c3841](https://github.com/rknightion/.github/commit/f7c384141560f806dbd74bc39bafe94be3d5bd09))


### Miscellaneous

* **deps:** update ghcr.io/rknightion/assistant-sandbox-tools:main docker digest to 4204c5a ([#449](https://github.com/rknightion/.github/issues/449)) ([d1119d4](https://github.com/rknightion/.github/commit/d1119d4da8b01dfe8ba39a8ee1e824d72230e48d))

## [1.39.0](https://github.com/rknightion/.github/compare/v1.38.0...v1.39.0) (2026-11-30)


### Features

* **vend:** enrol the BrewMDM repositories in the privacy sweep ([#443](https://github.com/rknightion/.github/issues/443)) ([461e687](https://github.com/rknightion/.github/commit/461e687082f5a4fe32371534af1ff102d66dfcbb))

## [1.38.0](https://github.com/rknightion/.github/compare/v1.37.1...v1.38.0) (2026-11-30)


### Features

* **privacy:** allow reserved test domains and sweep inside gzip ([#441](https://github.com/rknightion/.github/issues/441)) ([64dce39](https://github.com/rknightion/.github/commit/64dce3943464feba5af1891ac4a5360c6b3370ec))

## [1.37.1](https://github.com/rknightion/.github/compare/v1.37.0...v1.37.1) (2026-11-28)


### Build & CI

* dogfood the changes fast path in this repository's ci ([#434](https://github.com/rknightion/.github/issues/434)) ([ad50b94](https://github.com/rknightion/.github/commit/ad50b94243dd8d22780e22a0349313c6e84a7f64))

## [1.37.0](https://github.com/rknightion/.github/compare/v1.36.0...v1.37.0) (2026-11-28)


### Features

* **changes:** classify pull requests for CI fast paths ([#426](https://github.com/rknightion/.github/issues/426)) ([562853c](https://github.com/rknightion/.github/commit/562853cf200edc745c319b1d74fdf3b10fe74983))


### Miscellaneous

* **deps:** update ghcr.io/rknightion/assistant-sandbox-tools:main docker digest to ae7ead1 ([#431](https://github.com/rknightion/.github/issues/431)) ([41b04fd](https://github.com/rknightion/.github/commit/41b04fdac45c953c177ab916779a04c65c820d2f))

## [1.36.0](https://github.com/rknightion/.github/compare/v1.35.4...v1.36.0) (2026-11-28)


### Features

* **release:** daily chore releases, fewer release candidates and a lighter RC Trivy gate ([#423](https://github.com/rknightion/.github/issues/423)) ([85c5325](https://github.com/rknightion/.github/commit/85c532517726fbc498278a6671d171ff372ae1c3))

## [1.35.4](https://github.com/rknightion/.github/compare/v1.35.3...v1.35.4) (2026-11-28)


### Build & CI

* **deps:** update dependency ubuntu to v26 ([#129](https://github.com/rknightion/.github/issues/129)) ([c4fa1ac](https://github.com/rknightion/.github/commit/c4fa1acecdc8ffc0047d994e11f5e33f1c7c324c))
* report hub pin drift weekly and stop asking for just check before every push ([#422](https://github.com/rknightion/.github/issues/422)) ([42d3aad](https://github.com/rknightion/.github/commit/42d3aaddb174cc17a60734e471676e11dc285c2d))


### Miscellaneous

* **deps:** update ghcr.io/rknightion/assistant-sandbox-tools:main docker digest to 9845d8c ([#428](https://github.com/rknightion/.github/issues/428)) ([08a808c](https://github.com/rknightion/.github/commit/08a808c35f95c91009926149ff9041b72c61efa1))

## [1.35.3](https://github.com/rknightion/.github/compare/v1.35.2...v1.35.3) (2026-11-28)


### Build & CI

* accept the ubuntu-26.04 runner labels in the hub actionlint config ([#425](https://github.com/rknightion/.github/issues/425)) ([1f1bc4e](https://github.com/rknightion/.github/commit/1f1bc4e64cd9bf80a9b638c2f109c98f6d188cef))

## [1.35.2](https://github.com/rknightion/.github/compare/v1.35.1...v1.35.2) (2026-11-28)


### Build & CI

* skip lint-class reusables and CodeQL pushes when nothing relevant changed ([#420](https://github.com/rknightion/.github/issues/420)) ([d09c2bf](https://github.com/rknightion/.github/commit/d09c2bf95afe3755272a5d6f93c988c8efe94598))

## [1.35.1](https://github.com/rknightion/.github/compare/v1.35.0...v1.35.1) (2026-11-28)


### Build & CI

* drop harden-runner, trim ac-evidence and setup-just, fold backlog freeze, stop pr-metadata on edited ([#419](https://github.com/rknightion/.github/issues/419)) ([5a2f910](https://github.com/rknightion/.github/commit/5a2f91088b44716f1c7e56f98e7fe254950c46be))

## [1.35.0](https://github.com/rknightion/.github/compare/v1.34.1...v1.35.0) (2026-11-26)


### Features

* **vend:** vend the pull request template Issue and evidence block ([#413](https://github.com/rknightion/.github/issues/413)) ([5efb687](https://github.com/rknightion/.github/commit/5efb68717b03719e109eaa2a2769646ff87ce7bd))

## [1.34.1](https://github.com/rknightion/.github/compare/v1.34.0...v1.34.1) (2026-11-26)


### Bug Fixes

* **container-publish:** label the checked-out revision and a source licence ([#410](https://github.com/rknightion/.github/issues/410)) ([5d6d4d6](https://github.com/rknightion/.github/commit/5d6d4d60e033c92f35688b5f9b4602b4131946f8))

## [1.34.0](https://github.com/rknightion/.github/compare/v1.33.0...v1.34.0) (2026-11-26)


### Features

* **vend:** vend the Grafana Assistant sandbox Dockerfile ([#404](https://github.com/rknightion/.github/issues/404)) ([b767c33](https://github.com/rknightion/.github/commit/b767c331ae0743b3322984ac41a1ed0c86f94974))

## [1.33.0](https://github.com/rknightion/.github/compare/v1.32.9...v1.33.0) (2026-11-26)


### Features

* **sandbox:** publish a shared Grafana Assistant sandbox toolchain image ([#402](https://github.com/rknightion/.github/issues/402)) ([bcd310b](https://github.com/rknightion/.github/commit/bcd310b60f917bc204897edf8adf076e8299f389))

## [1.32.9](https://github.com/rknightion/.github/compare/v1.32.8...v1.32.9) (2026-11-26)


### Bug Fixes

* **container-publish:** retry the digest copy and chart push on a registry 404 ([#400](https://github.com/rknightion/.github/issues/400)) ([b7a46c5](https://github.com/rknightion/.github/commit/b7a46c51d336d9ac3ac7f0e3d15bf53a2e854b60))

## [1.32.8](https://github.com/rknightion/.github/compare/v1.32.7...v1.32.8) (2026-11-26)


### Miscellaneous

* remove the Cursor Cloud base image ([#398](https://github.com/rknightion/.github/issues/398)) ([a291d58](https://github.com/rknightion/.github/commit/a291d5855aa7a592941be1a3c990e8270285eb6d))

## [1.32.7](https://github.com/rknightion/.github/compare/v1.32.6...v1.32.7) (2026-11-26)


### Bug Fixes

* let callers pin the container publisher checkout ([#395](https://github.com/rknightion/.github/issues/395)) ([1fd00df](https://github.com/rknightion/.github/commit/1fd00dfa9fd2ad9d2501d88b242b1de4ab9f797d))

## [1.32.6](https://github.com/rknightion/.github/compare/v1.32.5...v1.32.6) (2026-11-25)


### Miscellaneous

* remove Bugbot config ([#392](https://github.com/rknightion/.github/issues/392)) ([ca68932](https://github.com/rknightion/.github/commit/ca6893254606e35cda692d8d10812e42421d827d))
* remove the .cursor folder ([#393](https://github.com/rknightion/.github/issues/393)) ([9882fcc](https://github.com/rknightion/.github/commit/9882fcce5270cda0ea0de4c26c13637908d2d9e9))

## [1.32.5](https://github.com/rknightion/.github/compare/v1.32.4...v1.32.5) (2026-11-24)


### Build & CI

* run PR metadata checks in their own workflow so body edits do not restart CI ([#386](https://github.com/rknightion/.github/issues/386)) ([58ccb93](https://github.com/rknightion/.github/commit/58ccb937980630263c466fc0b22b0ba53ee12936))

## [1.32.4](https://github.com/rknightion/.github/compare/v1.32.3...v1.32.4) (2026-11-24)


### Build & CI

* **deps:** update github/codeql-action action to v4.39.5 ([#382](https://github.com/rknightion/.github/issues/382)) ([83c289b](https://github.com/rknightion/.github/commit/83c289b15474b6ea5f845682d8fab445fe7c5d9d))
* **deps:** update sigstore/cosign-installer action to v4.1.4 ([#383](https://github.com/rknightion/.github/issues/383)) ([d312b85](https://github.com/rknightion/.github/commit/d312b85f8402a17000bff0cb6832f6fb67760908))

## [1.32.3](https://github.com/rknightion/.github/compare/v1.32.2...v1.32.3) (2026-11-24)


### Build & CI

* **deps:** update zizmorcore/zizmor-action action to v0.9.2 ([#378](https://github.com/rknightion/.github/issues/378)) ([1ab0b24](https://github.com/rknightion/.github/commit/1ab0b2456a6abebf597251034d8e59f2a98fd772))

## [1.32.2](https://github.com/rknightion/.github/compare/v1.32.1...v1.32.2) (2026-11-24)


### Build & CI

* **deps:** update zizmorcore/zizmor-action action to v0.9.1 ([#375](https://github.com/rknightion/.github/issues/375)) ([87c944d](https://github.com/rknightion/.github/commit/87c944dfbe02d7ab1dc983cb045b954ed71371e2))

## [1.32.1](https://github.com/rknightion/.github/compare/v1.32.0...v1.32.1) (2026-11-24)


### Build & CI

* **deps:** update anchore/sbom-action action to v0.24.4 ([#372](https://github.com/rknightion/.github/issues/372)) ([4d72d22](https://github.com/rknightion/.github/commit/4d72d22d726b9d572b41b6c2ca2490ea41569288))

## [1.32.0](https://github.com/rknightion/.github/compare/v1.31.11...v1.32.0) (2026-11-23)


### Features

* **ac-evidence:** accept one Evidence line in place of the evidence table ([#368](https://github.com/rknightion/.github/issues/368)) ([c56215d](https://github.com/rknightion/.github/commit/c56215db51679a35a48b0f6065f7d41366974cf2))

## [1.31.11](https://github.com/rknightion/.github/compare/v1.31.10...v1.31.11) (2026-11-23)


### Build & CI

* detect dotfile release-please configs and move CodeQL off pull requests ([e7ca46f](https://github.com/rknightion/.github/commit/e7ca46f7704ff3dd11db1a378da2e66888f6f217))


### Documentation

* **vended:** make review on demand and track work in labelled issues ([#362](https://github.com/rknightion/.github/issues/362)) ([e0a95ce](https://github.com/rknightion/.github/commit/e0a95ce880fb8a425b098cf6c5b17ee74f5dc6fe))

## [1.31.10](https://github.com/rknightion/.github/compare/v1.31.9...v1.31.10) (2026-11-23)


### Build & CI

* **deps:** update dependency zizmor to v1.33.1 ([#355](https://github.com/rknightion/.github/issues/355)) ([1605605](https://github.com/rknightion/.github/commit/160560540a68844bce43365bc321430106ceab30))

## [1.31.9](https://github.com/rknightion/.github/compare/v1.31.8...v1.31.9) (2026-11-22)


### Build & CI

* **deps:** update ghcr.io/zizmorcore/zizmor docker tag to v1.33.1 ([#351](https://github.com/rknightion/.github/issues/351)) ([b416b1f](https://github.com/rknightion/.github/commit/b416b1fb830617771f75a424516205645e9f258b))

## [1.31.8](https://github.com/rknightion/.github/compare/v1.31.7...v1.31.8) (2026-11-22)


### Build & CI

* **deps:** update zizmorcore/zizmor-action action to v0.9.0 ([#349](https://github.com/rknightion/.github/issues/349)) ([a86d135](https://github.com/rknightion/.github/commit/a86d135d5ecb4ec345e3a14cdd904a555246a703))

## [1.31.7](https://github.com/rknightion/.github/compare/v1.31.6...v1.31.7) (2026-11-22)


### Build & CI

* **deps:** update dependency zizmor to v1.33.0 ([#345](https://github.com/rknightion/.github/issues/345)) ([1862194](https://github.com/rknightion/.github/commit/1862194d53eacd7425ef8ea4908be7769bef0811))

## [1.31.6](https://github.com/rknightion/.github/compare/v1.31.5...v1.31.6) (2026-11-22)


### Build & CI

* **deps:** update actions/github-script action to v9 ([#343](https://github.com/rknightion/.github/issues/343)) ([f3f3ad7](https://github.com/rknightion/.github/commit/f3f3ad749729fb640ddac7fd686a694625818ada))

## [1.31.5](https://github.com/rknightion/.github/compare/v1.31.4...v1.31.5) (2026-11-22)


### Bug Fixes

* **setup-just:** verify fixed release downloads ([5563ee9](https://github.com/rknightion/.github/commit/5563ee9a7a35c94e5520b105f1560b1faf8a6a13)), closes [#1118](https://github.com/rknightion/.github/issues/1118)

## [1.31.4](https://github.com/rknightion/.github/compare/v1.31.3...v1.31.4) (2026-11-22)


### Bug Fixes

* **binaries:** keep release checkout tied to its tag ([5f51534](https://github.com/rknightion/.github/commit/5f515342255bcb4d0909687a26327639074cc35b)), closes [#1116](https://github.com/rknightion/.github/issues/1116)

## [1.31.3](https://github.com/rknightion/.github/compare/v1.31.2...v1.31.3) (2026-11-22)


### Build & CI

* **deps:** update ghcr.io/zizmorcore/zizmor docker tag to v1.33.0 ([#335](https://github.com/rknightion/.github/issues/335)) ([c7d5f08](https://github.com/rknightion/.github/commit/c7d5f087a081c2cc05b6a25c3e7ca9351bc44c3f))

## [1.31.2](https://github.com/rknightion/.github/compare/v1.31.1...v1.31.2) (2026-11-22)


### Build & CI

* **deps:** update dataaxiom/ghcr-cleanup-action action to v1.3.0 ([#333](https://github.com/rknightion/.github/issues/333)) ([91a08c7](https://github.com/rknightion/.github/commit/91a08c7093995704c82aaef5b7f5f9ebeb59e447))

## [1.31.1](https://github.com/rknightion/.github/compare/v1.31.0...v1.31.1) (2026-11-21)


### Bug Fixes

* **container-publish:** tag images with a 12-character sha to match the snapshot chart ([#330](https://github.com/rknightion/.github/issues/330)) ([6cbd368](https://github.com/rknightion/.github/commit/6cbd3682cd2d7f3352311be5c73d0b50be00938e))

## [1.31.0](https://github.com/rknightion/.github/compare/v1.30.36...v1.31.0) (2026-11-21)


### Features

* allow callers to suppress branch tags on prereleases ([c70ab6e](https://github.com/rknightion/.github/commit/c70ab6eca493b032d2efe284792964458099d6fc)), closes [#1113](https://github.com/rknightion/.github/issues/1113)

## [1.30.36](https://github.com/rknightion/.github/compare/v1.30.35...v1.30.36) (2026-11-21)


### Build & CI

* **renovate:** stop hub self-pin bumps cutting releases ([#322](https://github.com/rknightion/.github/issues/322)) ([09f8003](https://github.com/rknightion/.github/commit/09f80037496a32c28084fad3a2682c1da2b7525c))

## [1.30.35](https://github.com/rknightion/.github/compare/v1.30.34...v1.30.35) (2026-11-21)


### Build & CI

* **deps:** update rknightion/.github action to v1.30.31 ([#319](https://github.com/rknightion/.github/issues/319)) ([b6562e3](https://github.com/rknightion/.github/commit/b6562e3f8829f62737d2e0ca3f2e1ccc9712ff3e))

## [1.30.34](https://github.com/rknightion/.github/compare/v1.30.33...v1.30.34) (2026-11-21)


### Build & CI

* **deps:** update rknightion/.github action to v1.30.30 ([#317](https://github.com/rknightion/.github/issues/317)) ([1312278](https://github.com/rknightion/.github/commit/13122789532b97c8c82253b785d22633f2410d63))

## [1.30.33](https://github.com/rknightion/.github/compare/v1.30.32...v1.30.33) (2026-11-21)


### Build & CI

* **deps:** update rknightion/.github action to v1.30.29 ([#315](https://github.com/rknightion/.github/issues/315)) ([28deaa4](https://github.com/rknightion/.github/commit/28deaa48b726004024a02dccd8c60a623f2d9d87))

## [1.30.32](https://github.com/rknightion/.github/compare/v1.30.31...v1.30.32) (2026-11-21)


### Build & CI

* **deps:** update rknightion/.github action to v1.30.28 ([#313](https://github.com/rknightion/.github/issues/313)) ([8ac8eb0](https://github.com/rknightion/.github/commit/8ac8eb0fbabdbdc44f77371e32dc455ba18ecb4c))

## [1.30.31](https://github.com/rknightion/.github/compare/v1.30.30...v1.30.31) (2026-11-21)


### Build & CI

* **deps:** update rknightion/.github action to v1.30.27 ([#311](https://github.com/rknightion/.github/issues/311)) ([5489262](https://github.com/rknightion/.github/commit/54892622d422d4037b2d5b3f177cecae20108013))

## [1.30.30](https://github.com/rknightion/.github/compare/v1.30.29...v1.30.30) (2026-11-21)


### Build & CI

* **deps:** update rknightion/.github action to v1.30.26 ([#309](https://github.com/rknightion/.github/issues/309)) ([36483cb](https://github.com/rknightion/.github/commit/36483cb2e63f5c28ff8ace401442ef7c317b6a18))

## [1.30.29](https://github.com/rknightion/.github/compare/v1.30.28...v1.30.29) (2026-11-21)


### Build & CI

* **deps:** update rknightion/.github action to v1.30.25 ([#307](https://github.com/rknightion/.github/issues/307)) ([c09747f](https://github.com/rknightion/.github/commit/c09747fcee8ade1e112ec69c79ada6576a0274ab))

## [1.30.28](https://github.com/rknightion/.github/compare/v1.30.27...v1.30.28) (2026-11-21)


### Build & CI

* **deps:** update rknightion/.github action to v1.30.24 ([#305](https://github.com/rknightion/.github/issues/305)) ([1239955](https://github.com/rknightion/.github/commit/1239955f661e5f5e13ee70420363cb54528b0b79))

## [1.30.27](https://github.com/rknightion/.github/compare/v1.30.26...v1.30.27) (2026-11-21)


### Build & CI

* **deps:** update rknightion/.github action to v1.30.23 ([#303](https://github.com/rknightion/.github/issues/303)) ([ae9f023](https://github.com/rknightion/.github/commit/ae9f0233c17df1010167acff0e6e935b20627daa))

## [1.30.26](https://github.com/rknightion/.github/compare/v1.30.25...v1.30.26) (2026-11-21)


### Build & CI

* **deps:** update rknightion/.github action to v1.30.22 ([#301](https://github.com/rknightion/.github/issues/301)) ([0c257f7](https://github.com/rknightion/.github/commit/0c257f77aa8152a2c6400c19d9d76d9daffc7865))

## [1.30.25](https://github.com/rknightion/.github/compare/v1.30.24...v1.30.25) (2026-11-20)


### Build & CI

* **deps:** update rknightion/.github action to v1.30.21 ([#299](https://github.com/rknightion/.github/issues/299)) ([fd7d09d](https://github.com/rknightion/.github/commit/fd7d09ddddf9c559f40439aac78909d782bf6190))

## [1.30.24](https://github.com/rknightion/.github/compare/v1.30.23...v1.30.24) (2026-11-20)


### Build & CI

* **deps:** update rknightion/.github action to v1.30.20 ([#297](https://github.com/rknightion/.github/issues/297)) ([d449389](https://github.com/rknightion/.github/commit/d4493894d9317d651fb3573de37db5d00908b3b6))

## [1.30.23](https://github.com/rknightion/.github/compare/v1.30.22...v1.30.23) (2026-11-20)


### Build & CI

* **deps:** update rknightion/.github action to v1.30.19 ([#295](https://github.com/rknightion/.github/issues/295)) ([1fbd777](https://github.com/rknightion/.github/commit/1fbd777cb9871141ace3178d87a0e234ea55be53))

## [1.30.22](https://github.com/rknightion/.github/compare/v1.30.21...v1.30.22) (2026-11-20)


### Documentation

* name the fast pre-push gate and the retarget remedy ([#293](https://github.com/rknightion/.github/issues/293)) ([e1ad29c](https://github.com/rknightion/.github/commit/e1ad29cb99d1cc1004a72b78fefbe2342d2c410d))

## [1.30.21](https://github.com/rknightion/.github/compare/v1.30.20...v1.30.21) (2026-11-20)


### Build & CI

* **deps:** update rknightion/.github action to v1.30.17 ([#291](https://github.com/rknightion/.github/issues/291)) ([8d433fa](https://github.com/rknightion/.github/commit/8d433fa826fc995b00df34930ac0be328ba1688c))

## [1.30.20](https://github.com/rknightion/.github/compare/v1.30.19...v1.30.20) (2026-11-20)


### Build & CI

* **deps:** update rknightion/.github action to v1.30.16 ([#289](https://github.com/rknightion/.github/issues/289)) ([3c2527a](https://github.com/rknightion/.github/commit/3c2527aaede3df05ce5c1bc79375375e4698dd8a))

## [1.30.19](https://github.com/rknightion/.github/compare/v1.30.18...v1.30.19) (2026-11-20)


### Bug Fixes

* **vend:** quote the pre-pr-review description and lint plain frontmatter values ([#287](https://github.com/rknightion/.github/issues/287)) ([f132643](https://github.com/rknightion/.github/commit/f132643e6658fe7781489869aa6aeaf0c76b6835))

## [1.30.18](https://github.com/rknightion/.github/compare/v1.30.17...v1.30.18) (2026-11-20)


### Build & CI

* **deps:** update github/codeql-action action to v4.39.4 ([#282](https://github.com/rknightion/.github/issues/282)) ([eab3c9e](https://github.com/rknightion/.github/commit/eab3c9e56616f126c741c57f24d097a8889aabc7))
* **deps:** update rknightion/.github action to v1.30.14 ([#283](https://github.com/rknightion/.github/issues/283)) ([e5536a7](https://github.com/rknightion/.github/commit/e5536a7da4ec7e414eddd9f76c90e11ac2670389))
* **deps:** update rknightion/.github action to v1.30.15 ([#284](https://github.com/rknightion/.github/issues/284)) ([4d4de07](https://github.com/rknightion/.github/commit/4d4de0735c22550f97786663aa491db90c9ee917))
* **deps:** update step-security/harden-runner action to v2.23.0 ([#285](https://github.com/rknightion/.github/issues/285)) ([c7b905d](https://github.com/rknightion/.github/commit/c7b905db26170ae1534d1b27ee22139a4da8b4e3))

## [1.30.17](https://github.com/rknightion/.github/compare/v1.30.16...v1.30.17) (2026-11-20)


### Build & CI

* **deps:** update docker/login-action action to v4.8.0 ([#276](https://github.com/rknightion/.github/issues/276)) ([6efc17a](https://github.com/rknightion/.github/commit/6efc17a372004ad915e017265070bed10ca4b759))
* **deps:** update ghcr.io/zizmorcore/zizmor docker tag to v1.32.0 ([#277](https://github.com/rknightion/.github/issues/277)) ([75ade48](https://github.com/rknightion/.github/commit/75ade484c40ee9283e1a03c4db88dd7a7260ca39))
* **deps:** update ossf/scorecard-action action to v2.6.0 ([#278](https://github.com/rknightion/.github/issues/278)) ([4b705f8](https://github.com/rknightion/.github/commit/4b705f83b80b06a0e96db015b90dfecb80d76c1e))

## [1.30.16](https://github.com/rknightion/.github/compare/v1.30.15...v1.30.16) (2026-11-20)


### Build & CI

* **deps:** update dependency python to 3.15 ([#273](https://github.com/rknightion/.github/issues/273)) ([a2a21b7](https://github.com/rknightion/.github/commit/a2a21b7feb71ac5f0bf03e031f6a0e9906ec01dc))
* **deps:** update dependency zizmor to v1.32.0 ([#274](https://github.com/rknightion/.github/issues/274)) ([894da44](https://github.com/rknightion/.github/commit/894da44aae621af3dee3ead6f2a22e761550b6a7))

## [1.30.15](https://github.com/rknightion/.github/compare/v1.30.14...v1.30.15) (2026-11-20)


### Build & CI

* **deps:** update actions/setup-python action to v7.1.0 ([#267](https://github.com/rknightion/.github/issues/267)) ([a23e9f7](https://github.com/rknightion/.github/commit/a23e9f7ff04e5717433cbced857dd12742dd99ec))
* **deps:** update azure/setup-helm action to v5.1.0 ([#268](https://github.com/rknightion/.github/issues/268)) ([33b0e4c](https://github.com/rknightion/.github/commit/33b0e4c8bc2925cb74d9ca4f8e962c87f102d5f9))
* **deps:** update dependency goreleaser/goreleaser to v2.20.3 ([#269](https://github.com/rknightion/.github/issues/269)) ([1959753](https://github.com/rknightion/.github/commit/1959753b652b78a0e608047fe8e2b55cbb567c2e))

## [1.30.14](https://github.com/rknightion/.github/compare/v1.30.13...v1.30.14) (2026-11-20)


### Build & CI

* **deps:** update actions/setup-go action to v7.1.0 ([#264](https://github.com/rknightion/.github/issues/264)) ([48010fa](https://github.com/rknightion/.github/commit/48010fae7cb90fd0004ab03e4a4dd952a8b2a2c6))
* **deps:** update actions/setup-node action to v7.1.0 ([#265](https://github.com/rknightion/.github/issues/265)) ([4a2c95f](https://github.com/rknightion/.github/commit/4a2c95f8fadecbf6d8b9af18b4ed5864eae5bdd7))
* **deps:** update zizmorcore/zizmor-action action to v0.8.1 ([#263](https://github.com/rknightion/.github/issues/263)) ([3ea101e](https://github.com/rknightion/.github/commit/3ea101eedadbdccc94f2efca2ef59ca71a3084f3))

## [1.30.13](https://github.com/rknightion/.github/compare/v1.30.12...v1.30.13) (2026-11-20)


### Build & CI

* **deps:** update actions/dependency-review-action action to v5.0.1 ([#257](https://github.com/rknightion/.github/issues/257)) ([56ea682](https://github.com/rknightion/.github/commit/56ea682cf71a8692e9a372280084d6e162c972be))
* **deps:** update github/codeql-action action to v4.39.3 ([#258](https://github.com/rknightion/.github/issues/258)) ([ae67d9f](https://github.com/rknightion/.github/commit/ae67d9fc5419d45ba828de8eb2c5aa7e765a0c93))
* **deps:** update oras-project/setup-oras action to v2.0.4 ([#259](https://github.com/rknightion/.github/issues/259)) ([db6b956](https://github.com/rknightion/.github/commit/db6b956217224506e4dd48bebfe866c26b9fa605))
* **deps:** update sigstore/cosign-installer action to v4.1.3 ([#260](https://github.com/rknightion/.github/issues/260)) ([533c106](https://github.com/rknightion/.github/commit/533c106931d9957525517c995e470ce54bf58922))

## [1.30.12](https://github.com/rknightion/.github/compare/v1.30.11...v1.30.12) (2026-11-19)


### Miscellaneous

* add Cursor Cloud environment ([#252](https://github.com/rknightion/.github/issues/252)) ([f43336a](https://github.com/rknightion/.github/commit/f43336a5ddbddd0b388f02bc8278eda76d2032cb))

## [1.30.11](https://github.com/rknightion/.github/compare/v1.30.10...v1.30.11) (2026-11-19)


### Bug Fixes

* verify shared container image signatures before reuse ([#253](https://github.com/rknightion/.github/issues/253)) ([889fa92](https://github.com/rknightion/.github/commit/889fa92b5aa078b3e7eb66f9f6a192069d063428)), closes [#250](https://github.com/rknightion/.github/issues/250)

## [1.30.10](https://github.com/rknightion/.github/compare/v1.30.9...v1.30.10) (2026-11-18)


### Bug Fixes

* **ci:** allow diagnostic zizmor without SARIF upload ([#245](https://github.com/rknightion/.github/issues/245)) ([cda9a40](https://github.com/rknightion/.github/commit/cda9a4013ef1bcf79bff4c8a2cb3c932af306563))

## [1.30.9](https://github.com/rknightion/.github/compare/v1.30.8...v1.30.9) (2026-11-18)


### Miscellaneous

* review packed metadata scripts at high effort ([#242](https://github.com/rknightion/.github/issues/242)) ([ba95dd8](https://github.com/rknightion/.github/commit/ba95dd8037f5b047364aed9499fe03d3a0c3bc46)), closes [#237](https://github.com/rknightion/.github/issues/237)

## [1.30.8](https://github.com/rknightion/.github/compare/v1.30.7...v1.30.8) (2026-11-18)


### Miscellaneous

* configure Cursor review for shared GitHub workflows ([#238](https://github.com/rknightion/.github/issues/238)) ([5df023e](https://github.com/rknightion/.github/commit/5df023ef22c5531c22a3c085da88155f06ce05d8))

## [1.30.7](https://github.com/rknightion/.github/compare/v1.30.6...v1.30.7) (2026-11-18)


### Build & CI

* bound measured hub validation jobs ([3862104](https://github.com/rknightion/.github/commit/3862104910f41fd0d4146cf26754b86e17232810))
* pack pull-request metadata checks ([7b1d1df](https://github.com/rknightion/.github/commit/7b1d1df5ae19fc84d46ee684f8ac796cccc153d2))

## [1.30.6](https://github.com/rknightion/.github/compare/v1.30.5...v1.30.6) (2026-11-16)


### Bug Fixes

* **broker-token:** bound requests and retry pre-send failures ([#222](https://github.com/rknightion/.github/issues/222)) ([afbcaaa](https://github.com/rknightion/.github/commit/afbcaaa3db04dcf410a9e45e92db5cc130792034))

## [1.30.5](https://github.com/rknightion/.github/compare/v1.30.4...v1.30.5) (2026-11-11)


### Bug Fixes

* **vend:** keep vended text from pointing at files a consumer does not have ([#218](https://github.com/rknightion/.github/issues/218)) ([da0e056](https://github.com/rknightion/.github/commit/da0e056c29e0fbae1dff837ffaa922fe998ce92b)), closes [#214](https://github.com/rknightion/.github/issues/214)

## [1.30.4](https://github.com/rknightion/.github/compare/v1.30.3...v1.30.4) (2026-11-11)


### Bug Fixes

* **actions:** name the unresolved host, bracket IPv6 pins, escape the rejected just version ([#216](https://github.com/rknightion/.github/issues/216)) ([328d556](https://github.com/rknightion/.github/commit/328d55634ff13c1e7a3427c08e022dcc7bd2e373))

## [1.30.3](https://github.com/rknightion/.github/compare/v1.30.2...v1.30.3) (2026-11-09)


### Miscellaneous

* **loop:** drop the retired loop receiver key ([#209](https://github.com/rknightion/.github/issues/209)) ([07e0dbf](https://github.com/rknightion/.github/commit/07e0dbf0e44effdc917a560bc0bc7f1684a96c02))

## [1.30.2](https://github.com/rknightion/.github/compare/v1.30.1...v1.30.2) (2026-11-09)


### Miscellaneous

* **tracker:** move the board docs to history and delete the frozen backlog ([#207](https://github.com/rknightion/.github/issues/207)) ([546dd21](https://github.com/rknightion/.github/commit/546dd219787c07048a01eb7dec06b05fc2dd9674))

## [1.30.1](https://github.com/rknightion/.github/compare/v1.30.0...v1.30.1) (2026-11-09)


### Bug Fixes

* **vend:** stop git background maintenance racing the resync scratch cleanup ([#205](https://github.com/rknightion/.github/issues/205)) ([510c404](https://github.com/rknightion/.github/commit/510c404a4c0c0418c647c2fae65a815a8ac35e8a))

## [1.30.0](https://github.com/rknightion/.github/compare/v1.29.3...v1.30.0) (2026-11-09)


### Features

* **vended:** enrol m7kni/brewmdm-protocol ([f4732d6](https://github.com/rknightion/.github/commit/f4732d6fa8d8b961059f041d00760fb5ee4f8b55))


### Build & CI

* **actions:** clear zizmor findings in the composite actions ([2b9df70](https://github.com/rknightion/.github/commit/2b9df700539c402dac7e1b76f2a54f9e0a5ede54))
* **actions:** review fixes for the zizmor clean-up ([db10d2d](https://github.com/rknightion/.github/commit/db10d2d05b646aa909d1fa5b4a904be72286c032))
* wire the tracker move (ac-evidence, privacy-sweep, backlog-freeze, enforced zizmor) ([9f588b4](https://github.com/rknightion/.github/commit/9f588b42634ace59e0f9290a7af35d369f8eee3e))


### Miscellaneous

* **tracker:** track work in GitHub issues ([#200](https://github.com/rknightion/.github/issues/200)) ([b0a257d](https://github.com/rknightion/.github/commit/b0a257d5ef09ed33801b37eebdd2c9b9204d99cf))

## [1.29.3](https://github.com/rknightion/.github/compare/v1.29.2...v1.29.3) (2026-11-09)


### Miscellaneous

* **vended:** enrol m7kni/brewmdm-environments ([f201ecc](https://github.com/rknightion/.github/commit/f201eccb24cf4034eee80fe6912529ae70d92b70))

## [1.29.2](https://github.com/rknightion/.github/compare/v1.29.1...v1.29.2) (2026-11-09)


### Miscellaneous

* **vended:** enrol m7kni/brewmdm-linux-agent ([58475f5](https://github.com/rknightion/.github/commit/58475f56ba4feeda34a36fd3bc408b64b941de84))

## [1.29.1](https://github.com/rknightion/.github/compare/v1.29.0...v1.29.1) (2026-11-09)


### Miscellaneous

* **vended:** enrol BroTEK-Solutions/ha-addons ([9581f83](https://github.com/rknightion/.github/commit/9581f8308216eab722f84b74a21350ea8e4bee24))
* **vended:** enrol m7kni/rkps-awsinfra ([ca12846](https://github.com/rknightion/.github/commit/ca12846b94e2a666e91db896742f1386e2eeb3fe))

## [1.29.0](https://github.com/rknightion/.github/compare/v1.28.1...v1.29.0) (2026-11-08)


### Features

* **vended:** pin dzhng skills upstream-native with a lock, resync and checker rules ([02b97f1](https://github.com/rknightion/.github/commit/02b97f1575a14d7ef58c3874061ff3ec2cc7530f))


### Bug Fixes

* **vend:** check every swap destination before touching any; nested lock shapes are findings ([057c1c8](https://github.com/rknightion/.github/commit/057c1c8680dbbdebf57a72108da1bca8cd4c890d))
* **vend:** every resync refusal happens before any directory is touched ([ba51f16](https://github.com/rknightion/.github/commit/ba51f1661eb66e36ca72333dbd4a35b7c6d9e76b))
* **vend:** https or local sources only, no recipe interpolation, and Kodus findings ([2a333d6](https://github.com/rknightion/.github/commit/2a333d6107883763c576f0d09be7dcbf65575db3))
* **vend:** name rules match the whole name, so a trailing newline is refused ([40f3812](https://github.com/rknightion/.github/commit/40f3812a669d247a6b867201d3f11f4d6607dcec))
* **vend:** never replace a skill the lock did not pin; refuse case collisions and malformed locks ([1c998b8](https://github.com/rknightion/.github/commit/1c998b816a4d9ba59b2b4d189d989a936c8d6b92))
* **vend:** portable names only, full fetch, and direct tests of the write guards ([936e482](https://github.com/rknightion/.github/commit/936e482dde5f0c5ba2eb82f5777dd1c6354740c0))
* **vend:** refuse licence case variants and Windows device names; validate the lock source ([d677491](https://github.com/rknightion/.github/commit/d677491c39e6bcfcfb8e9b798369b59971b33187))
* **vend:** resync reads upstream from git objects and refuses symlinks ([555166d](https://github.com/rknightion/.github/commit/555166d42cb64370095f5d879dc04b8cc71f0c86))
* **vend:** resync refuses hostile upstream entry names and lock skill names ([4cb24c3](https://github.com/rknightion/.github/commit/4cb24c375e6f2fcd380413cace668f952af09fa8))


### Miscellaneous

* **vended:** enrol m7kni/synthkit-hosted in the contributor kit ([9dd9553](https://github.com/rknightion/.github/commit/9dd9553258eb1dbf54e1795b37d8b8a805937307))

## [1.28.1](https://github.com/rknightion/.github/compare/v1.28.0...v1.28.1) (2026-11-08)


### Miscellaneous

* **vended:** enrol rknightion/meraki-dashboard-ha ([dd042a9](https://github.com/rknightion/.github/commit/dd042a9a45f95b53692f6c1ecb83420c337ce61f))

## [1.28.0](https://github.com/rknightion/.github/compare/v1.27.0...v1.28.0) (2026-11-08)


### Features

* **zizmor:** runs-on and harden inputs for self-hosted callers ([b853d60](https://github.com/rknightion/.github/commit/b853d6058245846888d92f631d926a4d9edd5aa9))


### Miscellaneous

* **vended:** enrol rknightion/synthkit in the contributor kit ([6207f0f](https://github.com/rknightion/.github/commit/6207f0f0b1681b7a2577b728c33fd0d6e9643ecf))

## [1.27.0](https://github.com/rknightion/.github/compare/v1.26.12...v1.27.0) (2026-11-08)


### Features

* **zizmor:** enforce input fails pull requests on findings ([e14fdac](https://github.com/rknightion/.github/commit/e14fdac18ee81ab178113aac6da31361acd863ab))

## [1.26.12](https://github.com/rknightion/.github/compare/v1.26.11...v1.26.12) (2026-11-08)


### Miscellaneous

* **vended:** enrol rknightion/sf2loki ([f23fdfa](https://github.com/rknightion/.github/commit/f23fdfa9b77e5432ee83f0b3d30d2328add2847a))

## [1.26.11](https://github.com/rknightion/.github/compare/v1.26.10...v1.26.11) (2026-11-08)


### Miscellaneous

* **vended:** enrol rknightion/meraki-dashboard-exporter in the contributor kit ([d7c428a](https://github.com/rknightion/.github/commit/d7c428a2ff376c3acb11ed22f400f9336dbace21))

## [1.26.10](https://github.com/rknightion/.github/compare/v1.26.9...v1.26.10) (2026-11-08)


### Miscellaneous

* **vended:** enrol rknightion/paperless-ngx-dedupe ([4b89543](https://github.com/rknightion/.github/commit/4b895439e57071c704033ec372bfb4f03cb0ebf7))

## [1.26.9](https://github.com/rknightion/.github/compare/v1.26.8...v1.26.9) (2026-11-08)


### Bug Fixes

* **ac-evidence:** check cited proof paths that contain spaces ([336d187](https://github.com/rknightion/.github/commit/336d18732d74bb6ded5904b68d1c7e124d185f39))
* **judges:** fail closed off pull_request and keep the PR tree beside the judge ([af91d7c](https://github.com/rknightion/.github/commit/af91d7cb776bd42674ac2340a31069a4d391c19f))
* **privacy-sweep:** allow overlapping occurrences of one entry; document the caller guard for non-PR triggers ([dd8dc94](https://github.com/rknightion/.github/commit/dd8dc947415dccc533349514fe328314447f5b06))
* **privacy-sweep:** make allow entries fail closed ([faa6744](https://github.com/rknightion/.github/commit/faa67443d63d6d2e481d28053ed5254aedc995bd))
* **privacy-sweep:** prefix every finding line so a path cannot start a workflow command ([bc74b11](https://github.com/rknightion/.github/commit/bc74b114fbaa299fa253bae73788b613a7866acc))
* **privacy-sweep:** sweep the raw bytes of content behind a byte order mark ([8dcdfbb](https://github.com/rknightion/.github/commit/8dcdfbb65e34beaef2216d9cf4772f5415a038c9))
* **vend:** close a code fence only on a bare fence line ([ea4d711](https://github.com/rknightion/.github/commit/ea4d71113e13d6e6c1ff1e2bf26ac95b2aa2b8a9))


### Build & CI

* **vend-sync:** sync BroTEK-Solutions repositories too ([e213155](https://github.com/rknightion/.github/commit/e21315582d4f3f339dcf40380159038c3e630d8a))


### Documentation

* **ac-evidence:** a fork pull request runs the check like any other ([7852292](https://github.com/rknightion/.github/commit/7852292e0888649ca1ae9dbdec36478c50d5f803))
* **ac-evidence:** state the closing grammar and the paths the checker misses ([2230250](https://github.com/rknightion/.github/commit/22302508d241e33c91be7d756a9658adeca5d9eb))
* **vend:** state the workflow_run trust check plainly in the security review skill ([f884dc6](https://github.com/rknightion/.github/commit/f884dc68050c9f9fa779c9abf8e9f5769dc8812b))

## [1.26.8](https://github.com/rknightion/.github/compare/v1.26.7...v1.26.8) (2026-11-08)


### Miscellaneous

* **vended:** stop syncing the tracker-probe repositories ([a3a728b](https://github.com/rknightion/.github/commit/a3a728bf0abc6d1e93e4070336dd0ab5b1246774))

## [1.26.7](https://github.com/rknightion/.github/compare/v1.26.6...v1.26.7) (2026-11-08)


### Bug Fixes

* **vended:** run the sync on pushes to main that change the kit, not on releases ([9004594](https://github.com/rknightion/.github/commit/90045945a58fa4f5ffde21cefd07521806ac9027))

## [1.26.6](https://github.com/rknightion/.github/compare/v1.26.5...v1.26.6) (2026-11-08)


### Miscellaneous

* **vended:** enrol m7kni-net-site ([b391a2b](https://github.com/rknightion/.github/commit/b391a2bc46d1c2bbac2f5c158cfaffc779f3ab13))

## [1.26.5](https://github.com/rknightion/.github/compare/v1.26.4...v1.26.5) (2026-11-08)


### Miscellaneous

* **vended:** enrol transceiver-exporter ([5103c69](https://github.com/rknightion/.github/commit/5103c695888d7852c86ee016b9fd351454ddd6d3))

## [1.26.4](https://github.com/rknightion/.github/compare/v1.26.3...v1.26.4) (2026-11-08)


### Bug Fixes

* **privacy:** the PyPI token pattern needs the token's real prefix ([0a8adaf](https://github.com/rknightion/.github/commit/0a8adafaa1056700bd5599c060fd99e34a77a8c2))

## [1.26.3](https://github.com/rknightion/.github/compare/v1.26.2...v1.26.3) (2026-11-08)


### Miscellaneous

* **vended:** enrol openai2otel ([dd17f22](https://github.com/rknightion/.github/commit/dd17f221e4f79a4e8058a7850c2410bab94034ec))

## [1.26.2](https://github.com/rknightion/.github/compare/v1.26.1...v1.26.2) (2026-11-08)


### Documentation

* **vended:** an enrolled repository needs a required check for auto-merge ([64a34d2](https://github.com/rknightion/.github/commit/64a34d217567bc9d11a7ab708a542ad27905da56))

## [1.26.1](https://github.com/rknightion/.github/compare/v1.26.0...v1.26.1) (2026-11-08)


### Miscellaneous

* **backlog:** GHC-0010, GHC-0011 latent aligner ruleset edges ([3b15b63](https://github.com/rknightion/.github/commit/3b15b6377c86e113ec800ebbd172fe8ccc97f116))
* **vended:** enrol the two tracker-probe repositories ([27722c1](https://github.com/rknightion/.github/commit/27722c1a7515bf9be0d34d0413beab7905d243a0))

## [1.26.0](https://github.com/rknightion/.github/compare/v1.25.34...v1.26.0) (2026-11-08)


### Features

* **ac-evidence:** reusable acceptance-evidence check for pull requests that close issues ([980256a](https://github.com/rknightion/.github/commit/980256a1a33342f190dccb9646054e209c85752d))
* **vended:** contributor kit vended to every migrated repo ([88185d0](https://github.com/rknightion/.github/commit/88185d0ab1a57937e960bca2982298c8b61777d6))


### Bug Fixes

* **ac-evidence:** annotate each run with the pull request and head it judged ([18f3b95](https://github.com/rknightion/.github/commit/18f3b95fdac414cb19baa18ec41df35e9542ef96))
* **ac-evidence:** fixture commits ignore commit signing; caller docs say to write a caller from the example ([eaa1f73](https://github.com/rknightion/.github/commit/eaa1f739a54319d2573d66ab957ed9dceb89d6e9))
* **ac-evidence:** pin the checker with job.workflow_sha; state that auto-close is not bound to the checker ([c604de7](https://github.com/rknightion/.github/commit/c604de7fc7dc268cebfe7b1c664e54281bf00eb1))
* **check:** name the ac-evidence test file for node --test ([4c427b8](https://github.com/rknightion/.github/commit/4c427b8baf2c54965056e0fc729a48b51fef930c))
* **check:** pii-check reads NUL-bearing files as text ([54d4eec](https://github.com/rknightion/.github/commit/54d4eecfdd0b405e29202e28841ad003d09fd30e))
* **privacy:** sweep NUL-heavy content instead of refusing it ([01df3fa](https://github.com/rknightion/.github/commit/01df3fa019247129e9ceee2fff79ab839255e0d0))
* **vended:** address review findings ([b795e30](https://github.com/rknightion/.github/commit/b795e30de8572e1fde32496a9ec662ca85e16173))
* **vended:** allowlist spans on the original text; lint reports missing paths ([a2e31bf](https://github.com/rknightion/.github/commit/a2e31bf2b4edff43d3841b3972acdf32b0cdc4bc))
* **vended:** close review findings on the sync, record, sweep and skill lint ([1ac6646](https://github.com/rknightion/.github/commit/1ac6646c08cc26683a339fd2bad4e973d004e619))
* **vended:** close the second review's findings ([e83da5a](https://github.com/rknightion/.github/commit/e83da5a5387b799cd8bdf1ea614679882e6ba25c))
* **vended:** close the third review's sweep, sync and contributor findings ([160a427](https://github.com/rknightion/.github/commit/160a4271ca50dbe182db552732c43600c547d772))


### Documentation

* **vended:** contributors write Refs #N in the default guide; sweep docs match its NUL handling ([006f803](https://github.com/rknightion/.github/commit/006f8034c138ff93b5d0360d00d05b39babcd3ad))

## [1.25.34](https://github.com/rknightion/.github/compare/v1.25.33...v1.25.34) (2026-11-06)


### Miscellaneous

* retire legacy review configuration ([15a8ae7](https://github.com/rknightion/.github/commit/15a8ae7e79c6ff40f2d3f826f4905f7613355faa))

## [1.25.33](https://github.com/rknightion/.github/compare/v1.25.32...v1.25.33) (2026-11-03)


### Bug Fixes

* verify Trivy release downloads before container scans ([ab6ff50](https://github.com/rknightion/.github/commit/ab6ff50477ec266923e0106e3e8c7328de227ed6))


### Miscellaneous

* track verified scanner installation repair ([1effbfe](https://github.com/rknightion/.github/commit/1effbfeb7b37eff54a50accb96a8f5aaa5974898))

## [1.25.32](https://github.com/rknightion/.github/compare/v1.25.31...v1.25.32) (2026-10-29)


### Build & CI

* **deps:** update tailscale/github-action action to v4.4.0 ([#163](https://github.com/rknightion/.github/issues/163)) ([1557095](https://github.com/rknightion/.github/commit/15570950ea21a3ebf22702b5eb4006a7282552ae))

## [1.25.31](https://github.com/rknightion/.github/compare/v1.25.30...v1.25.31) (2026-10-28)


### Bug Fixes

* **zizmor:** disable self-repository until actionlint parses `$/` ([51cf913](https://github.com/rknightion/.github/commit/51cf91357fbb07965098b5f064b5f349dace448a))

## [1.25.30](https://github.com/rknightion/.github/compare/v1.25.29...v1.25.30) (2026-10-28)


### Bug Fixes

* **auto-rc:** refuse RCs for pull-request runs and commits off the default branch ([ba2d119](https://github.com/rknightion/.github/commit/ba2d119b2eb6100ad9f59104b5b10f76102ae2bb))

## [1.25.29](https://github.com/rknightion/.github/compare/v1.25.28...v1.25.29) (2026-10-27)


### Build & CI

* **deps:** update oras-project/setup-oras action to v2.0.3 ([#158](https://github.com/rknightion/.github/issues/158)) ([b116f08](https://github.com/rknightion/.github/commit/b116f0822b143f4a8da55ccd3b4b2b6a954fd1da))
* **deps:** update step-security/harden-runner action to v2.22.3 ([#159](https://github.com/rknightion/.github/issues/159)) ([07ace44](https://github.com/rknightion/.github/commit/07ace441e73152f810418189f66bff2fbbc32c2e))

## [1.25.28](https://github.com/rknightion/.github/compare/v1.25.27...v1.25.28) (2026-10-23)


### Build & CI

* **deps:** update docker/login-action action to v4.7.0 ([#156](https://github.com/rknightion/.github/issues/156)) ([bddc132](https://github.com/rknightion/.github/commit/bddc132e938bf6f36f92ec03c3215cf71cbf2646))

## [1.25.27](https://github.com/rknightion/.github/compare/v1.25.26...v1.25.27) (2026-10-23)


### Build & CI

* **deps:** update zizmorcore/zizmor-action action to v0.8.0 ([#154](https://github.com/rknightion/.github/issues/154)) ([e123499](https://github.com/rknightion/.github/commit/e12349908650545ebbb3477346655e6382b70aa5))

## [1.25.26](https://github.com/rknightion/.github/compare/v1.25.25...v1.25.26) (2026-10-23)


### Build & CI

* **deps:** update dependency goreleaser/goreleaser to v2.19.0 ([#152](https://github.com/rknightion/.github/issues/152)) ([c21fe11](https://github.com/rknightion/.github/commit/c21fe110a8b759cf77fded317a9cbcc13baaa1ac))
* **deps:** update tailscale/github-action action to v4.3.0 ([#151](https://github.com/rknightion/.github/issues/151)) ([7f44c45](https://github.com/rknightion/.github/commit/7f44c45dc9f91887f71370b4e7bdc4d3b74d3962))

## [1.25.25](https://github.com/rknightion/.github/compare/v1.25.24...v1.25.25) (2026-10-22)


### Build & CI

* **scorecard:** call the scorecard reusable locally to end the self-bump release loop ([d7fced8](https://github.com/rknightion/.github/commit/d7fced82fe68925339c6655848d84688e1a8abf9))

## [1.25.24](https://github.com/rknightion/.github/compare/v1.25.23...v1.25.24) (2026-10-22)


### Build & CI

* **deps:** update rknightion/.github action to v1.25.19 ([#148](https://github.com/rknightion/.github/issues/148)) ([f55cc7e](https://github.com/rknightion/.github/commit/f55cc7efadbb1f7b813ccef041cbd364fc168800))

## [1.25.23](https://github.com/rknightion/.github/compare/v1.25.22...v1.25.23) (2026-10-22)


### Build & CI

* **deps:** update rknightion/.github action to v1.25.18 ([#146](https://github.com/rknightion/.github/issues/146)) ([9b99591](https://github.com/rknightion/.github/commit/9b995911e79a46a592e1b9f32a6bad6e5024d5d2))

## [1.25.22](https://github.com/rknightion/.github/compare/v1.25.21...v1.25.22) (2026-10-22)


### Build & CI

* **deps:** update rknightion/.github action to v1.25.17 ([#144](https://github.com/rknightion/.github/issues/144)) ([0672878](https://github.com/rknightion/.github/commit/0672878ef17a4bc419e2f65de1b33da81adc4412))

## [1.25.21](https://github.com/rknightion/.github/compare/v1.25.20...v1.25.21) (2026-10-22)


### Build & CI

* **deps:** update rknightion/.github action to v1.25.16 ([#142](https://github.com/rknightion/.github/issues/142)) ([6d566db](https://github.com/rknightion/.github/commit/6d566db5cffc1b026cfa7aa07656c346eda2702b))

## [1.25.20](https://github.com/rknightion/.github/compare/v1.25.19...v1.25.20) (2026-10-21)


### Build & CI

* **deps:** update rknightion/.github action to v1.25.15 ([#140](https://github.com/rknightion/.github/issues/140)) ([a0ddc52](https://github.com/rknightion/.github/commit/a0ddc52ec835b8fc37549bb243c3928c55ecb47b))

## [1.25.19](https://github.com/rknightion/.github/compare/v1.25.18...v1.25.19) (2026-10-21)


### Build & CI

* **deps:** update rknightion/.github action to v1.25.14 ([#138](https://github.com/rknightion/.github/issues/138)) ([d8cc2b3](https://github.com/rknightion/.github/commit/d8cc2b3216a16c88bdcae935080ad738df998e57))

## [1.25.18](https://github.com/rknightion/.github/compare/v1.25.17...v1.25.18) (2026-10-21)


### Build & CI

* **deps:** update rknightion/.github action to v1.25.13 ([#136](https://github.com/rknightion/.github/issues/136)) ([10ddb79](https://github.com/rknightion/.github/commit/10ddb7956a1b1b134244e1772c1f6fa9f396ffa0))

## [1.25.17](https://github.com/rknightion/.github/compare/v1.25.16...v1.25.17) (2026-10-21)


### Build & CI

* **deps:** update github/codeql-action action to v4.39.1 ([#133](https://github.com/rknightion/.github/issues/133)) ([95c2efa](https://github.com/rknightion/.github/commit/95c2efae3f96f7f45df2b8b4699f89de86e85ecb))
* **deps:** update rknightion/.github action to v1.25.12 ([#134](https://github.com/rknightion/.github/issues/134)) ([1c56688](https://github.com/rknightion/.github/commit/1c56688957858e67996a4173c22a2556c3468d24))

## [1.25.16](https://github.com/rknightion/.github/compare/v1.25.15...v1.25.16) (2026-10-21)


### Build & CI

* **deps:** update ghcr.io/zizmorcore/zizmor docker tag to v1.31.1 ([#120](https://github.com/rknightion/.github/issues/120)) ([962624b](https://github.com/rknightion/.github/commit/962624bd42efaaaf160cbe0c0cf1ac2d9bf2c59b))
* **deps:** update rknightion/.github action to v1.25.11 ([#131](https://github.com/rknightion/.github/issues/131)) ([cbeb285](https://github.com/rknightion/.github/commit/cbeb285389535e4537cf7fab684d35828c6f09d7))

## [1.25.15](https://github.com/rknightion/.github/compare/v1.25.14...v1.25.15) (2026-10-21)


### Build & CI

* **deps:** update tailscale/github-action action to v4.2.0 ([#127](https://github.com/rknightion/.github/issues/127)) ([6f9bfe4](https://github.com/rknightion/.github/commit/6f9bfe44b4e291c6996f8889723d50068394f9f9))
* **deps:** update zizmorcore/zizmor-action action to v0.7.1 ([#128](https://github.com/rknightion/.github/issues/128)) ([bd8a9cd](https://github.com/rknightion/.github/commit/bd8a9cd07a8f5f96121102f81ba8ea0275b7086f))

## [1.25.14](https://github.com/rknightion/.github/compare/v1.25.13...v1.25.14) (2026-10-21)


### Build & CI

* **deps:** update github/codeql-action action to v4.39.0 ([#122](https://github.com/rknightion/.github/issues/122)) ([0061746](https://github.com/rknightion/.github/commit/0061746af23539a4ee4080a9ef6d2a6f4cee8979))
* **deps:** update goreleaser/goreleaser-action action to v7.3.0 ([#123](https://github.com/rknightion/.github/issues/123)) ([9a1a801](https://github.com/rknightion/.github/commit/9a1a801af461d8758fde5fd179fddc61d81ab3a3))
* **deps:** update ossf/scorecard-action action to v2.5.0 ([#124](https://github.com/rknightion/.github/issues/124)) ([5ca2cac](https://github.com/rknightion/.github/commit/5ca2cac9bede33ea84f55bb96ebb4c269cdc0735))
* **deps:** update step-security/harden-runner action to v2.22.2 ([#125](https://github.com/rknightion/.github/issues/125)) ([03c7bc4](https://github.com/rknightion/.github/commit/03c7bc40627d4a5799f331f6a20bab7a26c0e56d))

## [1.25.13](https://github.com/rknightion/.github/compare/v1.25.12...v1.25.13) (2026-10-21)


### Build & CI

* **deps:** update dependency casey/just to v1.59.0 ([#116](https://github.com/rknightion/.github/issues/116)) ([f8cbbc4](https://github.com/rknightion/.github/commit/f8cbbc4b41e63b6b3fee5ad0e63691632b367867))
* **deps:** update dependency zizmor to v1.31.1 ([#117](https://github.com/rknightion/.github/issues/117)) ([c71010c](https://github.com/rknightion/.github/commit/c71010c6fb761098095dd896b701a5de5d2899bc))
* **deps:** update docker/build-push-action action to v7.4.0 ([#118](https://github.com/rknightion/.github/issues/118)) ([87fddea](https://github.com/rknightion/.github/commit/87fddea2bd7cfbf67e3ed6a1d640106c1f243340))
* **deps:** update docker/setup-buildx-action action to v4.4.1 ([#119](https://github.com/rknightion/.github/issues/119)) ([fbc8131](https://github.com/rknightion/.github/commit/fbc8131e3624fc315a395ac2488d703dc2186b2d))

## [1.25.12](https://github.com/rknightion/.github/compare/v1.25.11...v1.25.12) (2026-10-21)


### Build & CI

* **deps:** update actions/download-artifact action to v8.0.2 ([#110](https://github.com/rknightion/.github/issues/110)) ([dcea63d](https://github.com/rknightion/.github/commit/dcea63dba8fad90cdba9f72dc98cb816b582568b))
* **deps:** update actions/upload-artifact action to v7.0.2 ([#111](https://github.com/rknightion/.github/issues/111)) ([2a45a16](https://github.com/rknightion/.github/commit/2a45a16dbd17534b2818239d25b2922dc9b182de))
* **deps:** update anchore/sbom-action action to v0.24.3 ([#112](https://github.com/rknightion/.github/issues/112)) ([1d6d255](https://github.com/rknightion/.github/commit/1d6d25585e537fd42d710b45481337b44dbbaba4))
* **deps:** update dependency goreleaser/goreleaser to v2.18.3 ([#113](https://github.com/rknightion/.github/issues/113)) ([8f0d0d4](https://github.com/rknightion/.github/commit/8f0d0d48406b741a355ecbb4e9573a654c5fc9f9))
* **deps:** update oras-project/setup-oras action to v2.0.2 ([#114](https://github.com/rknightion/.github/issues/114)) ([3b03c2f](https://github.com/rknightion/.github/commit/3b03c2f3143ede88b50ebf62e377a50d19b96b01))

## [1.25.11](https://github.com/rknightion/.github/compare/v1.25.10...v1.25.11) (2026-10-21)


### Bug Fixes

* **deps:** accept the official ubuntu-26.04 runner in actionlint ([4271851](https://github.com/rknightion/.github/commit/427185189b4a5a2b1160fd0a291d0d2b6d2d8a6b))

## [1.25.10](https://github.com/rknightion/.github/compare/v1.25.9...v1.25.10) (2026-10-21)


### Bug Fixes

* **deps:** restore Renovate custom version tracking ([4569957](https://github.com/rknightion/.github/commit/4569957a0ac7a77e32c2663e0977ad2edf97cbcb))
* **deps:** update shared scorecard workflow to v1.25.8 ([53e552d](https://github.com/rknightion/.github/commit/53e552d12406b58aae0d0af075ad6fbd3c3388e5))

## [1.25.9](https://github.com/rknightion/.github/compare/v1.25.8...v1.25.9) (2026-10-16)


### Documentation

* record verified secret-reader containment release ([9f9fa99](https://github.com/rknightion/.github/commit/9f9fa99e59ca9f314cd688166bfcc7385dba2c06))

## [1.25.8](https://github.com/rknightion/.github/compare/v1.25.7...v1.25.8) (2026-10-13)


### Bug Fixes

* **bao-secret:** contain temporary secrets and failure output ([17c1d6f](https://github.com/rknightion/.github/commit/17c1d6f1bb36c5f1616adfddc87a804a51bab2e9))

## [1.25.7](https://github.com/rknightion/.github/compare/v1.25.6...v1.25.7) (2026-10-12)


### Bug Fixes

* **container:** label stable image platforms with the semantic release version ([361f19e](https://github.com/rknightion/.github/commit/361f19e703843ef04b5db97e11cfd673b3eaa6ef))

## [1.25.6](https://github.com/rknightion/.github/compare/v1.25.5...v1.25.6) (2026-10-04)


### Miscellaneous

* **backlog:** capture actionlint ubuntu-26.04 fleet gap ([e7d0946](https://github.com/rknightion/.github/commit/e7d094653d706d8188efb01c010bb1e64e35a855))

## [1.25.5](https://github.com/rknightion/.github/compare/v1.25.4...v1.25.5) (2026-10-03)


### Documentation

* **loop:** adopt the lean LOOP.md and point at the loop contract ([89f3a51](https://github.com/rknightion/.github/commit/89f3a5156c4805d4788748ddb8d864da552d116d))


### Miscellaneous

* gitignore .pi/ for loop-pi runs [skip ci] ([efc2563](https://github.com/rknightion/.github/commit/efc2563661b50707f11bbcc68ceb875f76873322))

## [1.25.4](https://github.com/rknightion/.github/compare/v1.25.3...v1.25.4) (2026-09-26)


### Miscellaneous

* **release:** stop aligner-only changes under fleet/ cutting hub releases ([8cc3967](https://github.com/rknightion/.github/commit/8cc396722dbad45e59b825e4edaa7aeb3201e932))

## [1.25.3](https://github.com/rknightion/.github/compare/v1.25.2...v1.25.3) (2026-09-26)


### Bug Fixes

* **fleet:** keep pinning on where the org enforces it; report the refs that break ([a558374](https://github.com/rknightion/.github/commit/a558374571b2f65ec1ccca6b925062f4ce05c2c0))

## [1.25.2](https://github.com/rknightion/.github/compare/v1.25.1...v1.25.2) (2026-09-26)


### Bug Fixes

* **fleet:** switch pinning off where a nested ref is unpinned; read IP-allowlisted actions anonymously ([ce1f4f3](https://github.com/rknightion/.github/commit/ce1f4f31e3b5483a4080f71012af74745f5ec2a3))

## [1.25.1](https://github.com/rknightion/.github/compare/v1.25.0...v1.25.1) (2026-09-26)


### Bug Fixes

* **container-publish:** move the buildx cache to GHCR and stop Trivy's daily cache entries ([b26de71](https://github.com/rknightion/.github/commit/b26de71616a408e87e6e6f772e2d1153e85c2681))
* **fleet:** allowlist the actions nested inside allowed composite actions ([f264fa0](https://github.com/rknightion/.github/commit/f264fa0f297b81691ec31d953e74656714ef190d))
* **fleet:** check nested actions against the allowlist and pinning; let the org list govern org repos ([1dd0c31](https://github.com/rknightion/.github/commit/1dd0c3195317ceb0ed050cf65e2804317e99a9d2))
* **fleet:** raise org cache caps before the repo pass ([4edb938](https://github.com/rknightion/.github/commit/4edb938cab363fa74fe8146c81c8516de185209e))
* **fleet:** read security settings back; report ones GitHub ignores ([a630fe0](https://github.com/rknightion/.github/commit/a630fe0cbb711746e373e552a96c224642f753d8))

## [1.25.0](https://github.com/rknightion/.github/compare/v1.24.0...v1.25.0) (2026-09-26)


### Features

* **fleet:** declared repo-settings standard and aligner ([48355d4](https://github.com/rknightion/.github/commit/48355d41ce570c3904616be1bc8ee566535b969b))
* **fleet:** report findings that are new since the last full run ([02c3959](https://github.com/rknightion/.github/commit/02c39599ffbf01ff1f4c5c4b7ed945383847df52))


### Bug Fixes

* **fleet:** keep Issues on for private repos; allow taiki-e/install-action ([f930d65](https://github.com/rknightion/.github/commit/f930d65fbab704a5e0f5f8459017d0dee3448184))

## [1.24.0](https://github.com/rknightion/.github/compare/v1.23.0...v1.24.0) (2026-09-23)


### Features

* **container-publish:** add opt-in for unfixed Trivy findings ([e937a74](https://github.com/rknightion/.github/commit/e937a74cdf1ef5bc95664b8302c3f80148e90f35))

## [1.23.0](https://github.com/rknightion/.github/compare/v1.22.0...v1.23.0) (2026-09-20)


### Features

* **actionlint:** support self-hosted runners ([6c07aa3](https://github.com/rknightion/.github/commit/6c07aa37c746a4a9a89f80852d5f8c2cc82e948d))

## [1.22.0](https://github.com/rknightion/.github/compare/v1.21.1...v1.22.0) (2026-09-18)


### Features

* **ghcr-cleanup:** prune dev chart versions and allow a wider edge pattern ([9e53abf](https://github.com/rknightion/.github/commit/9e53abfae2695d99f601f8fd692eed9b1cc10038))

## [1.21.1](https://github.com/rknightion/.github/compare/v1.21.0...v1.21.1) (2026-09-13)


### Miscellaneous

* **reviews:** declare linked repositories for cross-repo review context ([30d6013](https://github.com/rknightion/.github/commit/30d601368f5621eba649081dbfb92691bcf24768))

## [1.21.0](https://github.com/rknightion/.github/compare/v1.20.1...v1.21.0) (2026-09-06)


### Features

* **container-publish:** allow a caller to name the image ([db2707e](https://github.com/rknightion/.github/commit/db2707eeb563706efc1b92ec969df0aba0193e02))

## [1.20.1](https://github.com/rknightion/.github/compare/v1.20.0...v1.20.1) (2026-09-05)


### Miscellaneous

* align CodeRabbit review configuration ([79f5bd8](https://github.com/rknightion/.github/commit/79f5bd8fd802ae788e6f279768688934b682ad66))

## [1.20.0](https://github.com/rknightion/.github/compare/v1.19.0...v1.20.0) (2026-09-04)


### Features

* **container-publish:** make the Trivy SARIF upload optional ([3af08b0](https://github.com/rknightion/.github/commit/3af08b0c7515cd09ba5061377e1942e4a59dc671))

## [1.19.0](https://github.com/rknightion/.github/compare/v1.18.2...v1.19.0) (2026-09-04)


### Features

* **container-publish:** make the build-provenance attestation optional ([559e514](https://github.com/rknightion/.github/commit/559e51443a52dade98ffa65f85e20b95dfc80898))

## [1.18.2](https://github.com/rknightion/.github/compare/v1.18.1...v1.18.2) (2026-09-02)


### Bug Fixes

* **codeql:** restore codeql-config.yml consumed by pinned callers ([09c52f4](https://github.com/rknightion/.github/commit/09c52f4a93141d95a4d5b1420d438861fe5640bb))

## [1.18.1](https://github.com/rknightion/.github/compare/v1.18.0...v1.18.1) (2026-09-01)


### Bug Fixes

* **container-publish:** scan OCI layouts before push ([e17ff96](https://github.com/rknightion/.github/commit/e17ff969ee2273736a4d9dfc0e0d073a9a93848c))

## [1.18.0](https://github.com/rknightion/.github/compare/v1.17.1...v1.18.0) (2026-09-01)


### Features

* **ci:** gate publication on security severity (MDE-0003) ([240da9e](https://github.com/rknightion/.github/commit/240da9e373020bf3bed9264c5bead071e56d79aa))

## [1.17.1](https://github.com/rknightion/.github/compare/v1.17.0...v1.17.1) (2026-08-29)


### Documentation

* **ci:** document just task surface ([84e2fbc](https://github.com/rknightion/.github/commit/84e2fbcd8a169602e994596f8f94c7f9d887207e))

## [1.17.0](https://github.com/rknightion/.github/compare/v1.16.0...v1.17.0) (2026-08-29)


### Features

* add bao-secret action for generic KV reads ([7f9080f](https://github.com/rknightion/.github/commit/7f9080f3b84a1bbbbee25f6c8e6143b12e22dd94))
* add binaries reusable; self-CI, release-please + Renovate automation ([9eaba49](https://github.com/rknightion/.github/commit/9eaba495bc5f41c780ea4508e52ea1a20330c04f))
* add broker-token composite action ([468cc01](https://github.com/rknightion/.github/commit/468cc0199b5e49cf854c719495f9e1828d9a7ff3))
* add reusable OpenSSF Scorecard workflow ([8537db9](https://github.com/rknightion/.github/commit/8537db9ace5d83b3cf0f6b4c75f0cf2e72450c1a))
* allow skipping the tailnet join for already-joined runners ([5c1bdf7](https://github.com/rknightion/.github/commit/5c1bdf7f2fb1456d4cb0089de1089b803135e940))
* **arm-automerge:** add require-label so a repo can release fully automatically ([d79a0c5](https://github.com/rknightion/.github/commit/d79a0c5cef46dfddc24d8d698d4fc4076d9f600c))
* **arm-automerge:** make the runner configurable ([27fba8b](https://github.com/rknightion/.github/commit/27fba8b9f16ea23466fcfea158640f28812ce9b3))
* **auto-rc:** add sha input so callers can trigger on workflow_run ([ec685e0](https://github.com/rknightion/.github/commit/ec685e063babbaed1917883cfa8dd7f0a88d8533))
* **binaries:** attest SLSA build provenance and attach it to the release ([7aa955c](https://github.com/rknightion/.github/commit/7aa955ca8134be9eac7bbd009317f35d6216bef5))
* **broker-token:** support runners already on the tailnet ([f55d65c](https://github.com/rknightion/.github/commit/f55d65c2f96358b49d871ea5515c48fa3bce1fef))
* **ci:** add reusable just gate ([5c718d5](https://github.com/rknightion/.github/commit/5c718d59954bd0e97c4e04d57b3dd02b8c10d229))
* **ci:** add the just task surface ([4497319](https://github.com/rknightion/.github/commit/4497319d950b5cc0cc15aa5cc6566f9f38b5841d))
* concurrency + job timeouts across all reusables ([a4c8662](https://github.com/rknightion/.github/commit/a4c8662649e4c3723d561f826736b8436a72c515))
* **container-publish:** add reusable multi-arch publish workflow ([e2e1cd4](https://github.com/rknightion/.github/commit/e2e1cd419b9e2f8c6185af99c8cb40c25ae9c412))
* **container-publish:** auto-inject VERSION build-arg (stripped tag / short sha) ([34562c9](https://github.com/rknightion/.github/commit/34562c9509ba239a593a27a7f2be25f5398ab550))
* **container-publish:** opt-in BuildKit OTEL build tracing ([eb29aab](https://github.com/rknightion/.github/commit/eb29aabc2233e17587a36d6883f59e3d2d0d6464))
* **container-publish:** time-sortable main snapshot chart version (ArgoCD) ([132d8a6](https://github.com/rknightion/.github/commit/132d8a61d5d2fcf8e0932cb9f56376ad1dbf54af))
* **fleet:** audit public repo settings and report drift ([9a79bbc](https://github.com/rknightion/.github/commit/9a79bbcb07aeb9e3d43b206e102801eed9f781ea))
* **fleet:** enable the weekly settings drift cron ([397938b](https://github.com/rknightion/.github/commit/397938b6e6fbf78ca4a888fc2034c988d3923d29))
* **fleet:** switch on the weekly repo-settings drift report ([908b3d6](https://github.com/rknightion/.github/commit/908b3d6d7937b437db5f835836cb5c85f7c3a8ee))
* **ghcr-cleanup:** add runs-on and harden inputs for self-hosted callers ([9dd6053](https://github.com/rknightion/.github/commit/9dd6053b99d7d52d042f96acb1c7349ab9b9e817))
* **helm-validate:** add a shared chart lint + render + schema-validation reusable ([905df03](https://github.com/rknightion/.github/commit/905df031654bc6927eb8339c6035c3b340d141ec))
* mint release-please token from the OpenBao broker ([0da8f49](https://github.com/rknightion/.github/commit/0da8f49263d4a6ccd1d1e2f8c8fe48fae0fc62a4))
* reach OpenBao via curl --resolve, and support in-cluster egress ([0104f58](https://github.com/rknightion/.github/commit/0104f5892b5ad5414c98bfdc213430dce083ad80))
* **snyk:** add reusable Snyk -&gt; Snyk Cloud monitor workflow ([39131d6](https://github.com/rknightion/.github/commit/39131d6288b110fa422a92ca2315cb4e7bafde21))
* **workflows:** add auto-rc reusable for automatic release candidates ([0043ba4](https://github.com/rknightion/.github/commit/0043ba42217751d3e403485d438bf90320dead1e))
* **workflows:** add auto-RC support workflows and fleet release sweep ([b340c7f](https://github.com/rknightion/.github/commit/b340c7f496648601087e8b56268c172f558b7054))


### Bug Fixes

* **actions:** fail clearly on unresolved Bao host ([f2c547a](https://github.com/rknightion/.github/commit/f2c547ab3f199be26bd439664edaa16cd72450d1))
* allow the JWT role to differ from the permission set ([d43f0d6](https://github.com/rknightion/.github/commit/d43f0d6140bee0438725500c8977a340d0f0407f))
* **auto-rc:** gh api rejects --slurp together with --jq ([abfb917](https://github.com/rknightion/.github/commit/abfb917ddc93841112e3b4cc3c90da0be0dd148f))
* **auto-rc:** treat a cancelled CI run as superseded, not failed ([3c70eb5](https://github.com/rknightion/.github/commit/3c70eb5f85aa5c288c23967533aeb23b32ab9607))
* **auto-rc:** warn instead of failing when CI is red ([e32ee05](https://github.com/rknightion/.github/commit/e32ee05fba532ff43a6e99f17b3da1b516305c8b))
* **bao-secret:** stop ::add-mask:: leaking multi-line secrets to the log ([ea66f8e](https://github.com/rknightion/.github/commit/ea66f8eac8f05d697f087337c2311bd484757e70))
* **bao:** make a secret leak structurally impossible, not merely avoided ([06d6727](https://github.com/rknightion/.github/commit/06d6727487515cd6628e01696af6f886f1421e04))
* **bao:** stop using curl --fail-with-body, it is not portable ([b57e328](https://github.com/rknightion/.github/commit/b57e328fd53127925b32501d2c48b42630b2e07d))
* **binaries:** don't hand the attest step a cosign signature bundle ([d1c590b](https://github.com/rknightion/.github/commit/d1c590b295b9d7f2535fadc7bc5e74f2eddbd512))
* **ci:** grant actions:read to the zizmor self-CI job ([f6daced](https://github.com/rknightion/.github/commit/f6daced16b779bc40d44a62274d07dc9b8c843fd))
* **ci:** verify actionlint downloads ([328bc72](https://github.com/rknightion/.github/commit/328bc72e11165b582079d424fd6b551221435250)), closes [#46](https://github.com/rknightion/.github/issues/46)
* **container-publish:** docker login in helm job so cosign can push chart signature ([87b35bf](https://github.com/rknightion/.github/commit/87b35bfaa5695ede899f7c6c2472e683ee8d4567))
* **container-publish:** keep the main chart version valid for every commit SHA ([3b135db](https://github.com/rknightion/.github/commit/3b135db545112f769452d13b8e2e4a3188d039de)), closes [#32](https://github.com/rknightion/.github/issues/32)
* **container-publish:** set GH_REPO on release-asset uploads ([4284c03](https://github.com/rknightion/.github/commit/4284c03e49b249f11bfc700ce0a4eded1fa7997a))
* **fleet:** grant id-token: write so the broker can mint ([1ddef41](https://github.com/rknightion/.github/commit/1ddef41375c4ee91624c4435f41cc2ebbb813580))
* **fleet:** park the drift cron until the App holds administration ([560656e](https://github.com/rknightion/.github/commit/560656ee53d475d7d4e7f096e13567600871e802))
* **fleet:** pass Tailscale identity to the broker on a hosted runner ([0772de6](https://github.com/rknightion/.github/commit/0772de69029b54445a9549142148e0f46c4f2bd8))
* **ghcr-cleanup:** flatten the protected-tags regex ([a363b59](https://github.com/rknightion/.github/commit/a363b594a7adc19292361081969f2d7af12026f7))
* **ghcr-cleanup:** raise the job timeout for a first-time prune ([3795c83](https://github.com/rknightion/.github/commit/3795c834a504255b1788477755fb56b1479717b7))
* **ghcr-cleanup:** stop the edge rule deleting stable releases ([2fa138d](https://github.com/rknightion/.github/commit/2fa138dfc8fa582001eaccb2b4f708ae463d9d0b))
* **helm-validate:** stop a trailing newline requesting a default render ([01bcffa](https://github.com/rknightion/.github/commit/01bcffad655a738a90399fdb8de2064cf37dd00c))
* keep the runner's own resolver when joining the tailnet ([b9ab5f8](https://github.com/rknightion/.github/commit/b9ab5f80961f2c29c47a8d7d5dff112b6551169c))
* **sweep:** report the last STABLE release, not the newest prerelease ([1f56d2e](https://github.com/rknightion/.github/commit/1f56d2ec709b71dd33799130e4f8807579170b38))


### Refactor

* **actions:** make next-rc-tag a composite action ([f7accf3](https://github.com/rknightion/.github/commit/f7accf32f4a97ef424230d3e32ad626077bc4af8))


### Build & CI

* add ci-success aggregator gate for Renovate automerge ([4369add](https://github.com/rknightion/.github/commit/4369add7433869dd464e5de7c331cdbc07a1298c)), closes [#13](https://github.com/rknightion/.github/issues/13)
* auto-assign maintainer on new issues (notify by email) ([db51115](https://github.com/rknightion/.github/commit/db51115b370bef0ad53825ba60d18675b2514490))
* bump the broker-token action pin ([d97ef42](https://github.com/rknightion/.github/commit/d97ef42f9c9649a34137870d05fae8cb206d8fc0))
* **deps:** update actions/attest-build-provenance action to v4.2.2 ([#45](https://github.com/rknightion/.github/issues/45)) ([9d6bb9b](https://github.com/rknightion/.github/commit/9d6bb9b47c0cd7108d9fe0b874935bccd436f442))
* **deps:** update actions/checkout action to v7.0.1 ([#26](https://github.com/rknightion/.github/issues/26)) ([91fdca5](https://github.com/rknightion/.github/commit/91fdca5f9f7ec370807c2cd7f0d914623fa6c0d1))
* **deps:** update actions/setup-go action to v7 ([#24](https://github.com/rknightion/.github/issues/24)) ([a1949e4](https://github.com/rknightion/.github/commit/a1949e42e5d09687c429cc23b130dec20db91645))
* **deps:** update actions/upload-artifact action to v7 ([#78](https://github.com/rknightion/.github/issues/78)) ([df98e2a](https://github.com/rknightion/.github/commit/df98e2a76d1e34e94e0f28e9583832c1536488f2))
* **deps:** update anchore/sbom-action action to v0.24.1 ([#67](https://github.com/rknightion/.github/issues/67)) ([edf55fa](https://github.com/rknightion/.github/commit/edf55fa2f7ec23844253c618ad7136780143bbde))
* **deps:** update anchore/sbom-action action to v0.24.2 ([#70](https://github.com/rknightion/.github/issues/70)) ([5ab9bc0](https://github.com/rknightion/.github/commit/5ab9bc001bc6c4dd397a02e56711c5689bd66a0f))
* **deps:** update dependency goreleaser/goreleaser to v2.17.0 ([#18](https://github.com/rknightion/.github/issues/18)) ([b17fbf3](https://github.com/rknightion/.github/commit/b17fbf3e97365fda331e93404f82cd051ec0b235))
* **deps:** update dependency goreleaser/goreleaser to v2.17.1 ([#35](https://github.com/rknightion/.github/issues/35)) ([97aae72](https://github.com/rknightion/.github/commit/97aae722476d1cef638f1dadc5138b0fb2c6a856))
* **deps:** update dependency goreleaser/goreleaser to v2.18.0 ([#60](https://github.com/rknightion/.github/issues/60)) ([d998d32](https://github.com/rknightion/.github/commit/d998d32c78aeb3e0ec0b434bec910b147136418d))
* **deps:** update docker/login-action action to v4.4.0 ([#16](https://github.com/rknightion/.github/issues/16)) ([eadda13](https://github.com/rknightion/.github/commit/eadda137ec5a015e700f716c31bc13948c0e69e3))
* **deps:** update docker/login-action action to v4.5.0 ([#29](https://github.com/rknightion/.github/issues/29)) ([0c46bc4](https://github.com/rknightion/.github/commit/0c46bc4352a58ff4a607ed82c33525ba15731245))
* **deps:** update docker/login-action action to v4.5.1 ([#33](https://github.com/rknightion/.github/issues/33)) ([753677b](https://github.com/rknightion/.github/commit/753677b09b35686a8caeea43e0d465269af382d1))
* **deps:** update docker/login-action action to v4.5.2 ([#36](https://github.com/rknightion/.github/issues/36)) ([90112ed](https://github.com/rknightion/.github/commit/90112edce5f2e6d5c4fdd829c6976a1411f847e1))
* **deps:** update docker/login-action action to v4.6.0 ([#37](https://github.com/rknightion/.github/issues/37)) ([aaf5b05](https://github.com/rknightion/.github/commit/aaf5b05211e740a14dbd09654326b63ca0151547))
* **deps:** update docker/setup-buildx-action action to v4.3.0 ([#55](https://github.com/rknightion/.github/issues/55)) ([4077d2c](https://github.com/rknightion/.github/commit/4077d2c3972c68a482b5487834933a69b7cb24cc))
* **deps:** update github/codeql-action action to v4.37.0 ([#22](https://github.com/rknightion/.github/issues/22)) ([49927d2](https://github.com/rknightion/.github/commit/49927d22cf1d85babc79e8cdf1f5751c884e9213))
* **deps:** update github/codeql-action action to v4.37.1 ([#25](https://github.com/rknightion/.github/issues/25)) ([7cd15a6](https://github.com/rknightion/.github/commit/7cd15a685736425653baf9e4afc242afd7655bb6))
* **deps:** update github/codeql-action action to v4.37.2 ([#27](https://github.com/rknightion/.github/issues/27)) ([1c6fb0f](https://github.com/rknightion/.github/commit/1c6fb0f44b9bd6aad4647615072a67ef9c79c285))
* **deps:** update github/codeql-action action to v4.37.3 ([#28](https://github.com/rknightion/.github/issues/28)) ([bfed06b](https://github.com/rknightion/.github/commit/bfed06b1e5f6c9f0209f55b1474b71ba18048782))
* **deps:** update github/codeql-action action to v4.37.4 ([#38](https://github.com/rknightion/.github/issues/38)) ([af12a75](https://github.com/rknightion/.github/commit/af12a754b33e6f35a63faf7fae414fb62a09d814))
* **deps:** update github/codeql-action action to v4.37.5 ([#42](https://github.com/rknightion/.github/issues/42)) ([dd11e93](https://github.com/rknightion/.github/commit/dd11e933a585d0fc665aca22ea06b488fe8bb1f2))
* **deps:** update github/codeql-action action to v4.37.6 ([#43](https://github.com/rknightion/.github/issues/43)) ([9d4fc3a](https://github.com/rknightion/.github/commit/9d4fc3a2978b42eca18b9259a85dba3ff7cdb773))
* **deps:** update github/codeql-action action to v4.37.7 ([#48](https://github.com/rknightion/.github/issues/48)) ([f75c257](https://github.com/rknightion/.github/commit/f75c257695aee3e83ecc9bbf94bcdf2117cf307b))
* **deps:** update github/codeql-action action to v4.37.8 ([#57](https://github.com/rknightion/.github/issues/57)) ([3807359](https://github.com/rknightion/.github/commit/3807359bfb67ad88b8b3853ce19a6d4562060a5d))
* **deps:** update github/codeql-action action to v4.37.9 ([#65](https://github.com/rknightion/.github/issues/65)) ([ae38515](https://github.com/rknightion/.github/commit/ae385159ce6a835c58fff92b32387def65a49924))
* **deps:** update hadolint/hadolint-action action to v3.4.0 ([#40](https://github.com/rknightion/.github/issues/40)) ([64a3fed](https://github.com/rknightion/.github/commit/64a3fed6716e354ab2a311f136fc703109cf762b))
* **deps:** update hadolint/hadolint-action action to v3.5.0 ([#63](https://github.com/rknightion/.github/issues/63)) ([b9f5d34](https://github.com/rknightion/.github/commit/b9f5d3461064bbdb12ea6e4cc9e7b51e9e868937))
* **deps:** update ossf/scorecard-action action to v2.4.4 ([#30](https://github.com/rknightion/.github/issues/30)) ([aff0ef6](https://github.com/rknightion/.github/commit/aff0ef69ce57f276035976bacd3e0ed7b5fb58aa))
* **deps:** update rknightion/.github action to v1.9.8 ([#73](https://github.com/rknightion/.github/issues/73)) ([8512368](https://github.com/rknightion/.github/commit/851236813e0534dfe9f24aca502e9cbc9f3d5be0))
* **deps:** update step-security/harden-runner action to v2.20.0 ([#20](https://github.com/rknightion/.github/issues/20)) ([a4e935f](https://github.com/rknightion/.github/commit/a4e935fa402f95d270b039acabf19d8ee843f1f9))
* **deps:** update step-security/harden-runner action to v2.20.1 ([#44](https://github.com/rknightion/.github/issues/44)) ([3df41d9](https://github.com/rknightion/.github/commit/3df41d927efc36b1637ed5e8d303d5c61b1f2041))
* **deps:** update step-security/harden-runner action to v2.21.0 ([#50](https://github.com/rknightion/.github/issues/50)) ([1d56dc9](https://github.com/rknightion/.github/commit/1d56dc9ac43a302da02cbfeb714631b99f0f77e7))
* **deps:** update zizmorcore/zizmor-action action to v0.6.0 ([#23](https://github.com/rknightion/.github/issues/23)) ([828d5ef](https://github.com/rknightion/.github/commit/828d5ef270500e44d2681c0a9164f43aed178bb7))
* **deps:** update zizmorcore/zizmor-action action to v0.6.1 ([#31](https://github.com/rknightion/.github/issues/31)) ([2a0565b](https://github.com/rknightion/.github/commit/2a0565b425a8779518d38006876153de5dcad20e))
* **deps:** update zizmorcore/zizmor-action action to v0.6.2 ([#41](https://github.com/rknightion/.github/issues/41)) ([2cef6f9](https://github.com/rknightion/.github/commit/2cef6f9a8c98b228dad17ea3c9abd0dea78a3f36))
* dogfood CodeQL actions analysis; Renovate-track the GoReleaser CLI version ([67fa076](https://github.com/rknightion/.github/commit/67fa0766e589ce971df597ad1c3692b20f723c1c))
* enforce just check in self-ci ([2e18e12](https://github.com/rknightion/.github/commit/2e18e12d53516fb0480894f1f5af65ded9108627))
* harden reusable workflows for fork PRs + first-party [@main](https://github.com/main) pin policy ([17626c1](https://github.com/rknightion/.github/commit/17626c13325fb83a09c6ace6db2d280d83bbd494))
* **release-please:** un-hide chore so action bumps land in releases ([d365eee](https://github.com/rknightion/.github/commit/d365eee8bf725c6d302f0286612d06dc2c86de6a)), closes [#15](https://github.com/rknightion/.github/issues/15)
* remove notify-maintainer-on-new-issue workflow ([0202d96](https://github.com/rknightion/.github/commit/0202d96e978bd709c594b1aa2ea1ca174e86ee0b))
* **renovate:** add canonical shared preset, treat Action SHAs as immutable ([7201765](https://github.com/rknightion/.github/commit/720176561c4eb865fb7a8609b33aee1471deb2e5))
* **renovate:** consolidate on self-hosted config.js, drop redundant preset ([01f9654](https://github.com/rknightion/.github/commit/01f9654e966f58996174b9a96277d216efb4750b))
* **renovate:** release action bumps by committing them as build(deps) ([de5c667](https://github.com/rknightion/.github/commit/de5c6676440deae4430bd642b3a5df97f66cc7b5)), closes [#14](https://github.com/rknightion/.github/issues/14)
* **renovate:** slim repo config to GoReleaser tracker only ([d8904fb](https://github.com/rknightion/.github/commit/d8904fb499e427e2e1154412c099768d94ea0440))
* run OpenSSF Scorecard on the hub repo too ([20bd0fa](https://github.com/rknightion/.github/commit/20bd0fadd295bf16e471a0144e887fb1bfc0460e))
* use our own arm-automerge reusable on this repo's release PRs ([117b069](https://github.com/rknightion/.github/commit/117b069953f8441569a558430fb6311b0962bd44))
* **zizmor:** apply unpinned-uses policy via auto-discovered .github/zizmor.yml ([0e80ff5](https://github.com/rknightion/.github/commit/0e80ff55d8b0bf7910f6f7048388657e0571f495))
* **zizmor:** require hash-pin for all uses, including first-party reusables ([7a03d31](https://github.com/rknightion/.github/commit/7a03d3150778d4b39c75440eb244a7feb23239d6))


### Documentation

* correct the permission-set input description ([1cd0af4](https://github.com/rknightion/.github/commit/1cd0af4cdb0f46266b34f3b981543e32e7c98b4a))
* document the four new release-automation workflows ([5095ea2](https://github.com/rknightion/.github/commit/5095ea299501253ccbd528ff4f1967d0e8136fac))
* re-import fan-out protocol (context-cost rules) ([b7deade](https://github.com/rknightion/.github/commit/b7deadeda2bf1b33a6c2ecc63964d2ff8b70a4e9))
* **tracker:** align canonical fan-out protocol ([fda5f3b](https://github.com/rknightion/.github/commit/fda5f3b9a3f88f187a827e85b33181ea5668478e))


### Miscellaneous

* **backlog:** add GHC-0003 — migrate the repo task surface to just ([a38cc71](https://github.com/rknightion/.github/commit/a38cc71c2081a2893b0b95cf28666ad2a2c56e44))
* **backlog:** add GHC-0004 — harvest egress audits, then move to block mode ([0f93339](https://github.com/rknightion/.github/commit/0f93339c6927ae51c478587852b6a9f21acd1cf1))
* **backlog:** open the parent task for the fleet justfile campaign ([1ee377f](https://github.com/rknightion/.github/commit/1ee377f1d46911a2e8b6d50241c634461aec794d))
* **backlog:** ratify ci as the sanctioned superset of check ([2802e25](https://github.com/rknightion/.github/commit/2802e25ea6be027d934f463608e65f0b9e95d5db))
* **backlog:** wire the fleet migration ordering into this task ([ce2749f](https://github.com/rknightion/.github/commit/ce2749f15452f38f51bbfa71836b6927bb05336a))
* **deps:** update docker/build-push-action action to v7.3.0 ([#8](https://github.com/rknightion/.github/issues/8)) ([53b9678](https://github.com/rknightion/.github/commit/53b96783f4e0ff4d67e85595e4f2a11a8be59e8e))
* **deps:** update docker/login-action action to v4.3.0 ([#9](https://github.com/rknightion/.github/issues/9)) ([d478792](https://github.com/rknightion/.github/commit/d4787920047bab8c27d878658418c016c4d0ed61))
* **deps:** update docker/metadata-action action to v6.2.0 ([#10](https://github.com/rknightion/.github/issues/10)) ([3592bb4](https://github.com/rknightion/.github/commit/3592bb41d28f5a4e40ed64dfa324ea594747e69f))
* **deps:** update docker/setup-buildx-action action to v4.2.0 ([#11](https://github.com/rknightion/.github/issues/11)) ([841c285](https://github.com/rknightion/.github/commit/841c28582efe2b6c0715d138608a3ddd5014fd2c))
* **deps:** update github/codeql-action action to v4.36.3 ([#7](https://github.com/rknightion/.github/issues/7)) ([381d47c](https://github.com/rknightion/.github/commit/381d47cb476ac56b6f5992fb346fdf961cdc00b8))
* **fleet:** record the settings audit as clean ([98d6a92](https://github.com/rknightion/.github/commit/98d6a921f2018ead7b86ca4b3fbb1c50e4f6e818))
* **hooks:** retire the repo-local Backlog guard for the global one ([8e44ba3](https://github.com/rknightion/.github/commit/8e44ba3d6041a9644022e57b47fb55bff7dc539b))
* **main:** release 1.10.0 ([#74](https://github.com/rknightion/.github/issues/74)) ([b3f1cef](https://github.com/rknightion/.github/commit/b3f1cef6e76ce206b01e1a3bae63ce115a1cf570))
* **main:** release 1.10.1 ([#75](https://github.com/rknightion/.github/issues/75)) ([99a633c](https://github.com/rknightion/.github/commit/99a633c653561f10ef871cac2f3b2e3aad13bb5f))
* **main:** release 1.11.0 ([#76](https://github.com/rknightion/.github/issues/76)) ([8739625](https://github.com/rknightion/.github/commit/873962525bd50b84dfdb3226efab8c8e2cd6a9a2))
* **main:** release 1.12.0 ([#77](https://github.com/rknightion/.github/issues/77)) ([c4fb6a5](https://github.com/rknightion/.github/commit/c4fb6a565837068423a8cdaa6db07384c6f5dd61))
* **main:** release 1.13.0 ([#79](https://github.com/rknightion/.github/issues/79)) ([5a2b8d0](https://github.com/rknightion/.github/commit/5a2b8d059084a79d11c9675f2fd07abd7003f915))
* **main:** release 1.14.0 ([#80](https://github.com/rknightion/.github/issues/80)) ([97f4a7a](https://github.com/rknightion/.github/commit/97f4a7ad0cd1ddd83562a30b9061ef8295242405))
* **main:** release 1.15.0 ([#81](https://github.com/rknightion/.github/issues/81)) ([0e21ae9](https://github.com/rknightion/.github/commit/0e21ae9045ca3e5ae522b711030b70c53b8d94be))
* **main:** release 1.15.1 ([#82](https://github.com/rknightion/.github/issues/82)) ([1ee5634](https://github.com/rknightion/.github/commit/1ee56349bfcf2568e538479918b9bdd1b9196309))
* **main:** release 1.16.0 ([#83](https://github.com/rknightion/.github/issues/83)) ([b5bd8ef](https://github.com/rknightion/.github/commit/b5bd8ef5c790b302a784d09b2f5f449ff77a1886))
* **main:** release 1.3.0 ([#2](https://github.com/rknightion/.github/issues/2)) ([d86fed4](https://github.com/rknightion/.github/commit/d86fed4bbd1ea0cc0009ea557dca9e63d2e088bd))
* **main:** release 1.3.1 ([#4](https://github.com/rknightion/.github/issues/4)) ([f316906](https://github.com/rknightion/.github/commit/f31690684f4292d1fe8e528618f7c8306fe27d9a))
* **main:** release 1.4.0 ([#5](https://github.com/rknightion/.github/issues/5)) ([8718898](https://github.com/rknightion/.github/commit/8718898e512efc196dba6888b7d20d7b21019bf2))
* **main:** release 1.4.1 ([#12](https://github.com/rknightion/.github/issues/12)) ([66ec45b](https://github.com/rknightion/.github/commit/66ec45b9243431ecb2a2585cc7bbd6d6af0398ff))
* **main:** release 1.4.2 ([#17](https://github.com/rknightion/.github/issues/17)) ([60bd1be](https://github.com/rknightion/.github/commit/60bd1bea8bb6c8cf45456e0daaf8c5ce4cb51b62))
* **main:** release 1.4.3 ([#19](https://github.com/rknightion/.github/issues/19)) ([65aedb6](https://github.com/rknightion/.github/commit/65aedb61754e9bf31e947c17409256ba0c58c637))
* **main:** release 1.5.0 ([#21](https://github.com/rknightion/.github/issues/21)) ([a4182f2](https://github.com/rknightion/.github/commit/a4182f2ed573c3b5015e195b797d1e96cf09a8bf))
* **main:** release 1.5.1 ([#34](https://github.com/rknightion/.github/issues/34)) ([0228d8b](https://github.com/rknightion/.github/commit/0228d8b9f1e36ff3a1d0906574d70fa174ddc7bf))
* **main:** release 1.6.0 ([#39](https://github.com/rknightion/.github/issues/39)) ([25bb335](https://github.com/rknightion/.github/commit/25bb3358282749dfb3d4f865579411253bc4beae))
* **main:** release 1.6.1 ([#47](https://github.com/rknightion/.github/issues/47)) ([09f7bac](https://github.com/rknightion/.github/commit/09f7bac7a5d4f59c031fffa8485ee376c9fedce0))
* **main:** release 1.7.0 ([#49](https://github.com/rknightion/.github/issues/49)) ([1e0f45b](https://github.com/rknightion/.github/commit/1e0f45bfdc28163f4e3ae99a7d497638ac6d9223))
* **main:** release 1.8.0 ([#53](https://github.com/rknightion/.github/issues/53)) ([08886c6](https://github.com/rknightion/.github/commit/08886c63bb10e8f23a2ce82a2ebbfce4d3ca932c))
* **main:** release 1.9.0 ([#54](https://github.com/rknightion/.github/issues/54)) ([a83125b](https://github.com/rknightion/.github/commit/a83125ba50572d13b55c5b4fb425dcb062f63eea))
* **main:** release 1.9.1 ([#56](https://github.com/rknightion/.github/issues/56)) ([3eccd1b](https://github.com/rknightion/.github/commit/3eccd1b2f86c998fde32790f370da41d10a4c89b))
* **main:** release 1.9.10 ([#71](https://github.com/rknightion/.github/issues/71)) ([9c3981d](https://github.com/rknightion/.github/commit/9c3981da69a2aa4eecd99e5740335219fd8c6a00))
* **main:** release 1.9.11 ([#72](https://github.com/rknightion/.github/issues/72)) ([30d4340](https://github.com/rknightion/.github/commit/30d43409fab7266a749ccf1a1c72ebcf79242d2c))
* **main:** release 1.9.2 ([#58](https://github.com/rknightion/.github/issues/58)) ([2616861](https://github.com/rknightion/.github/commit/26168618790b1fec60c02677343c60799ea23989))
* **main:** release 1.9.3 ([#59](https://github.com/rknightion/.github/issues/59)) ([8c1e891](https://github.com/rknightion/.github/commit/8c1e89103d1a86179c2e94356b85bedd7c543a42))
* **main:** release 1.9.4 ([#61](https://github.com/rknightion/.github/issues/61)) ([bc58399](https://github.com/rknightion/.github/commit/bc58399e49a8d8131a379f530fffe8c9659667f9))
* **main:** release 1.9.5 ([#62](https://github.com/rknightion/.github/issues/62)) ([510f11e](https://github.com/rknightion/.github/commit/510f11ef9cd1b707ec6d48870b8c7efcd4a3be04))
* **main:** release 1.9.6 ([#64](https://github.com/rknightion/.github/issues/64)) ([71aced7](https://github.com/rknightion/.github/commit/71aced73a92eed12a3483ebe8fb5e59877a119fb))
* **main:** release 1.9.7 ([#66](https://github.com/rknightion/.github/issues/66)) ([ff89dc2](https://github.com/rknightion/.github/commit/ff89dc29cee6fbe49128a19715ee3f60390be0dc))
* **main:** release 1.9.8 ([#68](https://github.com/rknightion/.github/issues/68)) ([0e56520](https://github.com/rknightion/.github/commit/0e56520d848f5fda8cbfa0bda17797ef41f2a5a7))
* **main:** release 1.9.9 ([#69](https://github.com/rknightion/.github/issues/69)) ([414aeb8](https://github.com/rknightion/.github/commit/414aeb877c157ce559592551b222bbd90db61ce7))
* migrate issue tracking to Backlog.md, archive closed issues ([d207874](https://github.com/rknightion/.github/commit/d207874ba8d15fed9d9ec3c11b7957139e1a293d))
* remove Snyk reusable workflow ([4958f0f](https://github.com/rknightion/.github/commit/4958f0f897bc3540af5f52029bd4a3672fe292be))
* **tracker:** add GHC-0002 for the release automation work ([35e7db7](https://github.com/rknightion/.github/commit/35e7db7ab55e014fe9c72747391b2d5bfe0d0414))
* **tracker:** record the rollout inventory and the defects it surfaced ([89acacb](https://github.com/rknightion/.github/commit/89acacbc1a7c902d84cb3a81b71ed78c7beefb4c))

## [1.16.0](https://github.com/rknightion/.github/compare/v1.15.1...v1.16.0) (2026-08-29)


### Features

* **ci:** add the just task surface ([4497319](https://github.com/rknightion/.github/commit/4497319d950b5cc0cc15aa5cc6566f9f38b5841d))


### Miscellaneous

* **hooks:** retire the repo-local Backlog guard for the global one ([8e44ba3](https://github.com/rknightion/.github/commit/8e44ba3d6041a9644022e57b47fb55bff7dc539b))

## [1.15.1](https://github.com/rknightion/.github/compare/v1.15.0...v1.15.1) (2026-08-29)


### Miscellaneous

* **backlog:** open the parent task for the fleet justfile campaign ([1ee377f](https://github.com/rknightion/.github/commit/1ee377f1d46911a2e8b6d50241c634461aec794d))

## [1.15.0](https://github.com/rknightion/.github/compare/v1.14.0...v1.15.0) (2026-08-29)


### Features

* **fleet:** enable the weekly settings drift cron ([397938b](https://github.com/rknightion/.github/commit/397938b6e6fbf78ca4a888fc2034c988d3923d29))

## [1.14.0](https://github.com/rknightion/.github/compare/v1.13.0...v1.14.0) (2026-08-29)


### Features

* **helm-validate:** add a shared chart lint + render + schema-validation reusable ([905df03](https://github.com/rknightion/.github/commit/905df031654bc6927eb8339c6035c3b340d141ec))


### Miscellaneous

* **fleet:** record the settings audit as clean ([98d6a92](https://github.com/rknightion/.github/commit/98d6a921f2018ead7b86ca4b3fbb1c50e4f6e818))

## [1.13.0](https://github.com/rknightion/.github/compare/v1.12.0...v1.13.0) (2026-08-29)


### Features

* **fleet:** switch on the weekly repo-settings drift report ([908b3d6](https://github.com/rknightion/.github/commit/908b3d6d7937b437db5f835836cb5c85f7c3a8ee))


### Bug Fixes

* **fleet:** grant id-token: write so the broker can mint ([1ddef41](https://github.com/rknightion/.github/commit/1ddef41375c4ee91624c4435f41cc2ebbb813580))
* **fleet:** park the drift cron until the App holds administration ([560656e](https://github.com/rknightion/.github/commit/560656ee53d475d7d4e7f096e13567600871e802))
* **fleet:** pass Tailscale identity to the broker on a hosted runner ([0772de6](https://github.com/rknightion/.github/commit/0772de69029b54445a9549142148e0f46c4f2bd8))


### Build & CI

* **deps:** update actions/upload-artifact action to v7 ([#78](https://github.com/rknightion/.github/issues/78)) ([df98e2a](https://github.com/rknightion/.github/commit/df98e2a76d1e34e94e0f28e9583832c1536488f2))

## [1.12.0](https://github.com/rknightion/.github/compare/v1.11.0...v1.12.0) (2026-08-29)


### Features

* **fleet:** audit public repo settings and report drift ([9a79bbc](https://github.com/rknightion/.github/commit/9a79bbcb07aeb9e3d43b206e102801eed9f781ea))

## [1.11.0](https://github.com/rknightion/.github/compare/v1.10.1...v1.11.0) (2026-08-29)


### Features

* **auto-rc:** add sha input so callers can trigger on workflow_run ([ec685e0](https://github.com/rknightion/.github/commit/ec685e063babbaed1917883cfa8dd7f0a88d8533))


### Miscellaneous

* **backlog:** ratify ci as the sanctioned superset of check ([2802e25](https://github.com/rknightion/.github/commit/2802e25ea6be027d934f463608e65f0b9e95d5db))

## [1.10.1](https://github.com/rknightion/.github/compare/v1.10.0...v1.10.1) (2026-08-29)


### Build & CI

* **deps:** update rknightion/.github action to v1.9.8 ([#73](https://github.com/rknightion/.github/issues/73)) ([8512368](https://github.com/rknightion/.github/commit/851236813e0534dfe9f24aca502e9cbc9f3d5be0))


### Miscellaneous

* **backlog:** add GHC-0004 — harvest egress audits, then move to block mode ([0f93339](https://github.com/rknightion/.github/commit/0f93339c6927ae51c478587852b6a9f21acd1cf1))

## [1.10.0](https://github.com/rknightion/.github/compare/v1.9.11...v1.10.0) (2026-08-29)


### Features

* **ghcr-cleanup:** add runs-on and harden inputs for self-hosted callers ([9dd6053](https://github.com/rknightion/.github/commit/9dd6053b99d7d52d042f96acb1c7349ab9b9e817))

## [1.9.11](https://github.com/rknightion/.github/compare/v1.9.10...v1.9.11) (2026-08-29)


### Miscellaneous

* **backlog:** wire the fleet migration ordering into this task ([ce2749f](https://github.com/rknightion/.github/commit/ce2749f15452f38f51bbfa71836b6927bb05336a))

## [1.9.10](https://github.com/rknightion/.github/compare/v1.9.9...v1.9.10) (2026-08-29)


### Build & CI

* **deps:** update anchore/sbom-action action to v0.24.2 ([#70](https://github.com/rknightion/.github/issues/70)) ([5ab9bc0](https://github.com/rknightion/.github/commit/5ab9bc001bc6c4dd397a02e56711c5689bd66a0f))

## [1.9.9](https://github.com/rknightion/.github/compare/v1.9.8...v1.9.9) (2026-08-28)


### Miscellaneous

* **backlog:** add GHC-0003 — migrate the repo task surface to just ([a38cc71](https://github.com/rknightion/.github/commit/a38cc71c2081a2893b0b95cf28666ad2a2c56e44))

## [1.9.8](https://github.com/rknightion/.github/compare/v1.9.7...v1.9.8) (2026-08-28)


### Build & CI

* **deps:** update anchore/sbom-action action to v0.24.1 ([#67](https://github.com/rknightion/.github/issues/67)) ([edf55fa](https://github.com/rknightion/.github/commit/edf55fa2f7ec23844253c618ad7136780143bbde))

## [1.9.7](https://github.com/rknightion/.github/compare/v1.9.6...v1.9.7) (2026-08-27)


### Build & CI

* **deps:** update github/codeql-action action to v4.37.9 ([#65](https://github.com/rknightion/.github/issues/65)) ([ae38515](https://github.com/rknightion/.github/commit/ae385159ce6a835c58fff92b32387def65a49924))

## [1.9.6](https://github.com/rknightion/.github/compare/v1.9.5...v1.9.6) (2026-08-25)


### Build & CI

* **deps:** update hadolint/hadolint-action action to v3.5.0 ([#63](https://github.com/rknightion/.github/issues/63)) ([b9f5d34](https://github.com/rknightion/.github/commit/b9f5d3461064bbdb12ea6e4cc9e7b51e9e868937))

## [1.9.5](https://github.com/rknightion/.github/compare/v1.9.4...v1.9.5) (2026-08-24)


### Build & CI

* bump the broker-token action pin ([d97ef42](https://github.com/rknightion/.github/commit/d97ef42f9c9649a34137870d05fae8cb206d8fc0))

## [1.9.4](https://github.com/rknightion/.github/compare/v1.9.3...v1.9.4) (2026-08-24)


### Build & CI

* **deps:** update dependency goreleaser/goreleaser to v2.18.0 ([#60](https://github.com/rknightion/.github/issues/60)) ([d998d32](https://github.com/rknightion/.github/commit/d998d32c78aeb3e0ec0b434bec910b147136418d))

## [1.9.3](https://github.com/rknightion/.github/compare/v1.9.2...v1.9.3) (2026-08-24)


### Bug Fixes

* **actions:** fail clearly on unresolved Bao host ([f2c547a](https://github.com/rknightion/.github/commit/f2c547ab3f199be26bd439664edaa16cd72450d1))

## [1.9.2](https://github.com/rknightion/.github/compare/v1.9.1...v1.9.2) (2026-08-22)


### Build & CI

* **deps:** update github/codeql-action action to v4.37.8 ([#57](https://github.com/rknightion/.github/issues/57)) ([3807359](https://github.com/rknightion/.github/commit/3807359bfb67ad88b8b3853ce19a6d4562060a5d))

## [1.9.1](https://github.com/rknightion/.github/compare/v1.9.0...v1.9.1) (2026-08-19)


### Build & CI

* **deps:** update docker/setup-buildx-action action to v4.3.0 ([#55](https://github.com/rknightion/.github/issues/55)) ([4077d2c](https://github.com/rknightion/.github/commit/4077d2c3972c68a482b5487834933a69b7cb24cc))

## [1.9.0](https://github.com/rknightion/.github/compare/v1.8.0...v1.9.0) (2026-08-18)


### Features

* **arm-automerge:** make the runner configurable ([27fba8b](https://github.com/rknightion/.github/commit/27fba8b9f16ea23466fcfea158640f28812ce9b3))

## [1.8.0](https://github.com/rknightion/.github/compare/v1.7.0...v1.8.0) (2026-08-18)


### Features

* **arm-automerge:** add require-label so a repo can release fully automatically ([d79a0c5](https://github.com/rknightion/.github/commit/d79a0c5cef46dfddc24d8d698d4fc4076d9f600c))


### Bug Fixes

* **auto-rc:** warn instead of failing when CI is red ([e32ee05](https://github.com/rknightion/.github/commit/e32ee05fba532ff43a6e99f17b3da1b516305c8b))
* **ghcr-cleanup:** raise the job timeout for a first-time prune ([3795c83](https://github.com/rknightion/.github/commit/3795c834a504255b1788477755fb56b1479717b7))
* **sweep:** report the last STABLE release, not the newest prerelease ([1f56d2e](https://github.com/rknightion/.github/commit/1f56d2ec709b71dd33799130e4f8807579170b38))


### Build & CI

* use our own arm-automerge reusable on this repo's release PRs ([117b069](https://github.com/rknightion/.github/commit/117b069953f8441569a558430fb6311b0962bd44))


### Miscellaneous

* **tracker:** add GHC-0002 for the release automation work ([35e7db7](https://github.com/rknightion/.github/commit/35e7db7ab55e014fe9c72747391b2d5bfe0d0414))
* **tracker:** record the rollout inventory and the defects it surfaced ([89acacb](https://github.com/rknightion/.github/commit/89acacbc1a7c902d84cb3a81b71ed78c7beefb4c))

## [1.7.0](https://github.com/rknightion/.github/compare/v1.6.1...v1.7.0) (2026-08-18)


### Features

* **workflows:** add auto-rc reusable for automatic release candidates ([0043ba4](https://github.com/rknightion/.github/commit/0043ba42217751d3e403485d438bf90320dead1e))
* **workflows:** add auto-RC support workflows and fleet release sweep ([b340c7f](https://github.com/rknightion/.github/commit/b340c7f496648601087e8b56268c172f558b7054))


### Bug Fixes

* **auto-rc:** gh api rejects --slurp together with --jq ([abfb917](https://github.com/rknightion/.github/commit/abfb917ddc93841112e3b4cc3c90da0be0dd148f))
* **auto-rc:** treat a cancelled CI run as superseded, not failed ([3c70eb5](https://github.com/rknightion/.github/commit/3c70eb5f85aa5c288c23967533aeb23b32ab9607))
* **ghcr-cleanup:** flatten the protected-tags regex ([a363b59](https://github.com/rknightion/.github/commit/a363b594a7adc19292361081969f2d7af12026f7))
* **ghcr-cleanup:** stop the edge rule deleting stable releases ([2fa138d](https://github.com/rknightion/.github/commit/2fa138dfc8fa582001eaccb2b4f708ae463d9d0b))


### Refactor

* **actions:** make next-rc-tag a composite action ([f7accf3](https://github.com/rknightion/.github/commit/f7accf32f4a97ef424230d3e32ad626077bc4af8))


### Build & CI

* **deps:** update github/codeql-action action to v4.37.7 ([#48](https://github.com/rknightion/.github/issues/48)) ([f75c257](https://github.com/rknightion/.github/commit/f75c257695aee3e83ecc9bbf94bcdf2117cf307b))
* **deps:** update step-security/harden-runner action to v2.21.0 ([#50](https://github.com/rknightion/.github/issues/50)) ([1d56dc9](https://github.com/rknightion/.github/commit/1d56dc9ac43a302da02cbfeb714631b99f0f77e7))


### Documentation

* document the four new release-automation workflows ([5095ea2](https://github.com/rknightion/.github/commit/5095ea299501253ccbd528ff4f1967d0e8136fac))
* re-import fan-out protocol (context-cost rules) ([b7deade](https://github.com/rknightion/.github/commit/b7deadeda2bf1b33a6c2ecc63964d2ff8b70a4e9))
* **tracker:** align canonical fan-out protocol ([fda5f3b](https://github.com/rknightion/.github/commit/fda5f3b9a3f88f187a827e85b33181ea5668478e))


### Miscellaneous

* migrate issue tracking to Backlog.md, archive closed issues ([d207874](https://github.com/rknightion/.github/commit/d207874ba8d15fed9d9ec3c11b7957139e1a293d))

## [1.6.1](https://github.com/rknightion/.github/compare/v1.6.0...v1.6.1) (2026-08-12)


### Bug Fixes

* **ci:** verify actionlint downloads ([328bc72](https://github.com/rknightion/.github/commit/328bc72e11165b582079d424fd6b551221435250)), closes [#46](https://github.com/rknightion/.github/issues/46)

## [1.6.0](https://github.com/rknightion/.github/compare/v1.5.1...v1.6.0) (2026-08-08)


### Features

* add bao-secret action for generic KV reads ([7f9080f](https://github.com/rknightion/.github/commit/7f9080f3b84a1bbbbee25f6c8e6143b12e22dd94))
* add broker-token composite action ([468cc01](https://github.com/rknightion/.github/commit/468cc0199b5e49cf854c719495f9e1828d9a7ff3))
* allow skipping the tailnet join for already-joined runners ([5c1bdf7](https://github.com/rknightion/.github/commit/5c1bdf7f2fb1456d4cb0089de1089b803135e940))
* **broker-token:** support runners already on the tailnet ([f55d65c](https://github.com/rknightion/.github/commit/f55d65c2f96358b49d871ea5515c48fa3bce1fef))
* mint release-please token from the OpenBao broker ([0da8f49](https://github.com/rknightion/.github/commit/0da8f49263d4a6ccd1d1e2f8c8fe48fae0fc62a4))
* reach OpenBao via curl --resolve, and support in-cluster egress ([0104f58](https://github.com/rknightion/.github/commit/0104f5892b5ad5414c98bfdc213430dce083ad80))


### Bug Fixes

* allow the JWT role to differ from the permission set ([d43f0d6](https://github.com/rknightion/.github/commit/d43f0d6140bee0438725500c8977a340d0f0407f))
* **bao-secret:** stop ::add-mask:: leaking multi-line secrets to the log ([ea66f8e](https://github.com/rknightion/.github/commit/ea66f8eac8f05d697f087337c2311bd484757e70))
* **bao:** make a secret leak structurally impossible, not merely avoided ([06d6727](https://github.com/rknightion/.github/commit/06d6727487515cd6628e01696af6f886f1421e04))
* **bao:** stop using curl --fail-with-body, it is not portable ([b57e328](https://github.com/rknightion/.github/commit/b57e328fd53127925b32501d2c48b42630b2e07d))
* keep the runner's own resolver when joining the tailnet ([b9ab5f8](https://github.com/rknightion/.github/commit/b9ab5f80961f2c29c47a8d7d5dff112b6551169c))


### Build & CI

* **deps:** update actions/attest-build-provenance action to v4.2.2 ([#45](https://github.com/rknightion/.github/issues/45)) ([9d6bb9b](https://github.com/rknightion/.github/commit/9d6bb9b47c0cd7108d9fe0b874935bccd436f442))
* **deps:** update github/codeql-action action to v4.37.4 ([#38](https://github.com/rknightion/.github/issues/38)) ([af12a75](https://github.com/rknightion/.github/commit/af12a754b33e6f35a63faf7fae414fb62a09d814))
* **deps:** update github/codeql-action action to v4.37.5 ([#42](https://github.com/rknightion/.github/issues/42)) ([dd11e93](https://github.com/rknightion/.github/commit/dd11e933a585d0fc665aca22ea06b488fe8bb1f2))
* **deps:** update github/codeql-action action to v4.37.6 ([#43](https://github.com/rknightion/.github/issues/43)) ([9d4fc3a](https://github.com/rknightion/.github/commit/9d4fc3a2978b42eca18b9259a85dba3ff7cdb773))
* **deps:** update hadolint/hadolint-action action to v3.4.0 ([#40](https://github.com/rknightion/.github/issues/40)) ([64a3fed](https://github.com/rknightion/.github/commit/64a3fed6716e354ab2a311f136fc703109cf762b))
* **deps:** update step-security/harden-runner action to v2.20.1 ([#44](https://github.com/rknightion/.github/issues/44)) ([3df41d9](https://github.com/rknightion/.github/commit/3df41d927efc36b1637ed5e8d303d5c61b1f2041))
* **deps:** update zizmorcore/zizmor-action action to v0.6.2 ([#41](https://github.com/rknightion/.github/issues/41)) ([2cef6f9](https://github.com/rknightion/.github/commit/2cef6f9a8c98b228dad17ea3c9abd0dea78a3f36))


### Documentation

* correct the permission-set input description ([1cd0af4](https://github.com/rknightion/.github/commit/1cd0af4cdb0f46266b34f3b981543e32e7c98b4a))

## [1.5.1](https://github.com/rknightion/.github/compare/v1.5.0...v1.5.1) (2026-07-30)


### Build & CI

* **deps:** update dependency goreleaser/goreleaser to v2.17.1 ([#35](https://github.com/rknightion/.github/issues/35)) ([97aae72](https://github.com/rknightion/.github/commit/97aae722476d1cef638f1dadc5138b0fb2c6a856))
* **deps:** update docker/login-action action to v4.5.1 ([#33](https://github.com/rknightion/.github/issues/33)) ([753677b](https://github.com/rknightion/.github/commit/753677b09b35686a8caeea43e0d465269af382d1))
* **deps:** update docker/login-action action to v4.5.2 ([#36](https://github.com/rknightion/.github/issues/36)) ([90112ed](https://github.com/rknightion/.github/commit/90112edce5f2e6d5c4fdd829c6976a1411f847e1))
* **deps:** update docker/login-action action to v4.6.0 ([#37](https://github.com/rknightion/.github/issues/37)) ([aaf5b05](https://github.com/rknightion/.github/commit/aaf5b05211e740a14dbd09654326b63ca0151547))

## [1.5.0](https://github.com/rknightion/.github/compare/v1.4.3...v1.5.0) (2026-07-24)


### Features

* **binaries:** attest SLSA build provenance and attach it to the release ([7aa955c](https://github.com/rknightion/.github/commit/7aa955ca8134be9eac7bbd009317f35d6216bef5))


### Bug Fixes

* **binaries:** don't hand the attest step a cosign signature bundle ([d1c590b](https://github.com/rknightion/.github/commit/d1c590b295b9d7f2535fadc7bc5e74f2eddbd512))
* **container-publish:** keep the main chart version valid for every commit SHA ([3b135db](https://github.com/rknightion/.github/commit/3b135db545112f769452d13b8e2e4a3188d039de)), closes [#32](https://github.com/rknightion/.github/issues/32)


### Build & CI

* **deps:** update actions/checkout action to v7.0.1 ([#26](https://github.com/rknightion/.github/issues/26)) ([91fdca5](https://github.com/rknightion/.github/commit/91fdca5f9f7ec370807c2cd7f0d914623fa6c0d1))
* **deps:** update actions/setup-go action to v7 ([#24](https://github.com/rknightion/.github/issues/24)) ([a1949e4](https://github.com/rknightion/.github/commit/a1949e42e5d09687c429cc23b130dec20db91645))
* **deps:** update docker/login-action action to v4.5.0 ([#29](https://github.com/rknightion/.github/issues/29)) ([0c46bc4](https://github.com/rknightion/.github/commit/0c46bc4352a58ff4a607ed82c33525ba15731245))
* **deps:** update github/codeql-action action to v4.37.0 ([#22](https://github.com/rknightion/.github/issues/22)) ([49927d2](https://github.com/rknightion/.github/commit/49927d22cf1d85babc79e8cdf1f5751c884e9213))
* **deps:** update github/codeql-action action to v4.37.1 ([#25](https://github.com/rknightion/.github/issues/25)) ([7cd15a6](https://github.com/rknightion/.github/commit/7cd15a685736425653baf9e4afc242afd7655bb6))
* **deps:** update github/codeql-action action to v4.37.2 ([#27](https://github.com/rknightion/.github/issues/27)) ([1c6fb0f](https://github.com/rknightion/.github/commit/1c6fb0f44b9bd6aad4647615072a67ef9c79c285))
* **deps:** update github/codeql-action action to v4.37.3 ([#28](https://github.com/rknightion/.github/issues/28)) ([bfed06b](https://github.com/rknightion/.github/commit/bfed06b1e5f6c9f0209f55b1474b71ba18048782))
* **deps:** update ossf/scorecard-action action to v2.4.4 ([#30](https://github.com/rknightion/.github/issues/30)) ([aff0ef6](https://github.com/rknightion/.github/commit/aff0ef69ce57f276035976bacd3e0ed7b5fb58aa))
* **deps:** update step-security/harden-runner action to v2.20.0 ([#20](https://github.com/rknightion/.github/issues/20)) ([a4e935f](https://github.com/rknightion/.github/commit/a4e935fa402f95d270b039acabf19d8ee843f1f9))
* **deps:** update zizmorcore/zizmor-action action to v0.6.0 ([#23](https://github.com/rknightion/.github/issues/23)) ([828d5ef](https://github.com/rknightion/.github/commit/828d5ef270500e44d2681c0a9164f43aed178bb7))
* **deps:** update zizmorcore/zizmor-action action to v0.6.1 ([#31](https://github.com/rknightion/.github/issues/31)) ([2a0565b](https://github.com/rknightion/.github/commit/2a0565b425a8779518d38006876153de5dcad20e))

## [1.4.3](https://github.com/rknightion/.github/compare/v1.4.2...v1.4.3) (2026-07-05)


### Build & CI

* **deps:** update dependency goreleaser/goreleaser to v2.17.0 ([#18](https://github.com/rknightion/.github/issues/18)) ([b17fbf3](https://github.com/rknightion/.github/commit/b17fbf3e97365fda331e93404f82cd051ec0b235))

## [1.4.2](https://github.com/rknightion/.github/compare/v1.4.1...v1.4.2) (2026-07-04)


### Build & CI

* **deps:** update docker/login-action action to v4.4.0 ([#16](https://github.com/rknightion/.github/issues/16)) ([eadda13](https://github.com/rknightion/.github/commit/eadda137ec5a015e700f716c31bc13948c0e69e3))

## [1.4.1](https://github.com/rknightion/.github/compare/v1.4.0...v1.4.1) (2026-07-03)


### Build & CI

* add ci-success aggregator gate for Renovate automerge ([4369add](https://github.com/rknightion/.github/commit/4369add7433869dd464e5de7c331cdbc07a1298c)), closes [#13](https://github.com/rknightion/.github/issues/13)
* **release-please:** un-hide chore so action bumps land in releases ([d365eee](https://github.com/rknightion/.github/commit/d365eee8bf725c6d302f0286612d06dc2c86de6a)), closes [#15](https://github.com/rknightion/.github/issues/15)
* **renovate:** release action bumps by committing them as build(deps) ([de5c667](https://github.com/rknightion/.github/commit/de5c6676440deae4430bd642b3a5df97f66cc7b5)), closes [#14](https://github.com/rknightion/.github/issues/14)
* run OpenSSF Scorecard on the hub repo too ([20bd0fa](https://github.com/rknightion/.github/commit/20bd0fadd295bf16e471a0144e887fb1bfc0460e))


### Miscellaneous

* **deps:** update docker/build-push-action action to v7.3.0 ([#8](https://github.com/rknightion/.github/issues/8)) ([53b9678](https://github.com/rknightion/.github/commit/53b96783f4e0ff4d67e85595e4f2a11a8be59e8e))
* **deps:** update docker/login-action action to v4.3.0 ([#9](https://github.com/rknightion/.github/issues/9)) ([d478792](https://github.com/rknightion/.github/commit/d4787920047bab8c27d878658418c016c4d0ed61))
* **deps:** update docker/metadata-action action to v6.2.0 ([#10](https://github.com/rknightion/.github/issues/10)) ([3592bb4](https://github.com/rknightion/.github/commit/3592bb41d28f5a4e40ed64dfa324ea594747e69f))
* **deps:** update docker/setup-buildx-action action to v4.2.0 ([#11](https://github.com/rknightion/.github/issues/11)) ([841c285](https://github.com/rknightion/.github/commit/841c28582efe2b6c0715d138608a3ddd5014fd2c))
* **deps:** update github/codeql-action action to v4.36.3 ([#7](https://github.com/rknightion/.github/issues/7)) ([381d47c](https://github.com/rknightion/.github/commit/381d47cb476ac56b6f5992fb346fdf961cdc00b8))

## [1.4.0](https://github.com/rknightion/.github/compare/v1.3.1...v1.4.0) (2026-07-03)


### Features

* add reusable OpenSSF Scorecard workflow ([8537db9](https://github.com/rknightion/.github/commit/8537db9ace5d83b3cf0f6b4c75f0cf2e72450c1a))


### Build & CI

* remove notify-maintainer-on-new-issue workflow ([0202d96](https://github.com/rknightion/.github/commit/0202d96e978bd709c594b1aa2ea1ca174e86ee0b))
* **renovate:** add canonical shared preset, treat Action SHAs as immutable ([7201765](https://github.com/rknightion/.github/commit/720176561c4eb865fb7a8609b33aee1471deb2e5))
* **renovate:** consolidate on self-hosted config.js, drop redundant preset ([01f9654](https://github.com/rknightion/.github/commit/01f9654e966f58996174b9a96277d216efb4750b))
* **renovate:** slim repo config to GoReleaser tracker only ([d8904fb](https://github.com/rknightion/.github/commit/d8904fb499e427e2e1154412c099768d94ea0440))

## [1.3.1](https://github.com/rknightion/.github/compare/v1.3.0...v1.3.1) (2026-06-29)


### Bug Fixes

* **container-publish:** set GH_REPO on release-asset uploads ([4284c03](https://github.com/rknightion/.github/commit/4284c03e49b249f11bfc700ce0a4eded1fa7997a))

## [1.3.0](https://github.com/rknightion/.github/compare/v1.2.0...v1.3.0) (2026-06-29)


### Features

* concurrency + job timeouts across all reusables ([a4c8662](https://github.com/rknightion/.github/commit/a4c8662649e4c3723d561f826736b8436a72c515))


### Bug Fixes

* **ci:** grant actions:read to the zizmor self-CI job ([f6daced](https://github.com/rknightion/.github/commit/f6daced16b779bc40d44a62274d07dc9b8c843fd))


### Build & CI

* dogfood CodeQL actions analysis; Renovate-track the GoReleaser CLI version ([67fa076](https://github.com/rknightion/.github/commit/67fa0766e589ce971df597ad1c3692b20f723c1c))
