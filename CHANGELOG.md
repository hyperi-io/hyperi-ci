# Changelog

Rendered by CI and committed back at the end of a release -- do not edit by
hand. Release notes also appear on the GitHub Releases page, one per tag.

## [2.17.95](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.94...v2.17.95) (2027-01-02)

### Bug Fixes

* **static-libs:** patch librdkafka's dropped partition starts ([d27b5db](https://github.com/hyperi-io/hyperi-ci/commit/d27b5db9397b8f34f9e04f96f4afc6dad8b9baa3)), references [confluentinc/librdkafka#5591](https://github.com/confluentinc/librdkafka/issues/5591) [confluentinc/librdkafka#5614](https://github.com/confluentinc/librdkafka/issues/5614)
* **static-libs:** pin the release with the patched librdkafka ([5f8f845](https://github.com/hyperi-io/hyperi-ci/commit/5f8f8451bf445615ff3f19bae6e4fce5ab9b64be)), closes [confluentinc/librdkafka#5591](https://github.com/confluentinc/librdkafka/issues/5591)

## [2.17.94](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.93...v2.17.94) (2026-12-31)

### Bug Fixes

* **memory-watch:** name the machine at the top of the test record ([2e4a01f](https://github.com/hyperi-io/hyperi-ci/commit/2e4a01f65f7a181f44c79d0b5525948e3d90869c))

## [2.17.93](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.92...v2.17.93) (2026-12-31)

### Bug Fixes

* **native-deps:** stop a stalled apt fetch and run it again ([0c29c70](https://github.com/hyperi-io/hyperi-ci/commit/0c29c7065b596bb9f6c2878dcc0744e8df26c952))

## [2.17.92](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.91...v2.17.92) (2026-12-31)

### Bug Fixes

* **licenses:** leave out the template's do-not-edit line ([9deddc3](https://github.com/hyperi-io/hyperi-ci/commit/9deddc378a9a3d41b44a798999e42e49921d4a76))
* **licenses:** use same-owner push remote for repo name ([7e192cd](https://github.com/hyperi-io/hyperi-ci/commit/7e192cd1aa2f6711142dd2220a8037dd0e207928))

## [2.17.91](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.90...v2.17.91) (2026-12-31)

### Bug Fixes

* **licenses:** move a repo to another licence with one command ([2ea7cd6](https://github.com/hyperi-io/hyperi-ci/commit/2ea7cd653a3ee867bf92aab9e9b89d1abc32d4cd))
* **licenses:** skip a nested worktree or submodule ([04826d6](https://github.com/hyperi-io/hyperi-ci/commit/04826d69e6b75e34c168a95e59a33db9b502d535))
* **rust:** name Quality and Test in the release tail's needs ([11e8296](https://github.com/hyperi-io/hyperi-ci/commit/11e8296aa32fb7e0e21fc749d1b1c7f412002fe5))

## [2.17.90](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.89...v2.17.90) (2026-12-31)

### Bug Fixes

* **licenses:** recognise the usual Apache-2.0 text ([370e2d1](https://github.com/hyperi-io/hyperi-ci/commit/370e2d1fd739ff8e6174012c6a3b72893304927b))
* **licenses:** ship every licence file in our wheel ([61edff6](https://github.com/hyperi-io/hyperi-ci/commit/61edff6f4c961e640cebe09d4d62454c6a92305a))
* **licenses:** stop when NOTICE can't be read ([7bec782](https://github.com/hyperi-io/hyperi-ci/commit/7bec782429967f5e2063f4d8e597ccbcdb02fc2c))

## [2.17.89](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.88...v2.17.89) (2026-12-31)

### Bug Fixes

* **ci:** allow 90 minutes for rehearsals and isolate tests ([dd0f41b](https://github.com/hyperi-io/hyperi-ci/commit/dd0f41b9db137feb202125aaf973bf96acbb6893))
* **licenses:** check and align a repo's own licence files ([375d469](https://github.com/hyperi-io/hyperi-ci/commit/375d4691c9801f7cbd902b1fb88dc6b51c2f5ba9))
* **licenses:** stop at any uncommitted licence edit ([e79f461](https://github.com/hyperi-io/hyperi-ci/commit/e79f46193d3acd6c9c6af5e5d71c09446f80466a))
* **rust:** check Cargo.lock before a repo's own gates run ([d29acb9](https://github.com/hyperi-io/hyperi-ci/commit/d29acb95226cfa4dc2a77009ff699972017b857e))
* **rust:** compile Kani proofs on a pull request ([289bb2a](https://github.com/hyperi-io/hyperi-ci/commit/289bb2a03e2a63420886608e1504cb007bb07719))
* **rust:** fail the build on a stale Cargo.lock ([a22efac](https://github.com/hyperi-io/hyperi-ci/commit/a22efacf36df89b0baf705cfd3b2b8c7c5361653))
* **rust:** leave out Kani flags the manifest gives ([d74c36f](https://github.com/hyperi-io/hyperi-ci/commit/d74c36f14966eae521f70bbae160b5b77c7bb976))
* **rust:** log CPU wait and disk stall in the test record ([77553d8](https://github.com/hyperi-io/hyperi-ci/commit/77553d8190ae69f1cc0ae49276b362108edddf0c))

## [2.17.88](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.87...v2.17.88) (2026-12-30)

### Bug Fixes

* **licenses:** keep the licence and NOTICE a repo has when migrating ([c6b4dc0](https://github.com/hyperi-io/hyperi-ci/commit/c6b4dc014c6d279c955f523622014320c02adefc))
* **quality:** ship dependency licence texts ([f27f34c](https://github.com/hyperi-io/hyperi-ci/commit/f27f34c1a94bc3192e294e0597c85b7cbc1107b0))
* **rust:** check a crate's public API under `check --strict` ([6f40242](https://github.com/hyperi-io/hyperi-ci/commit/6f402423c0a21749e1ff293e58ffdc701aceb3c2))
* **rust:** compare every crate when a release adds one ([50d19c0](https://github.com/hyperi-io/hyperi-ci/commit/50d19c02cedc7d1b505b8a0d1ff6d4257daaa561)), closes [#1302](https://github.com/hyperi-io/hyperi-ci/issues/1302)

## [2.17.87](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.86...v2.17.87) (2026-12-29)

### Bug Fixes

* **release:** name `hyperi-ci release` in the version guards ([6dc8038](https://github.com/hyperi-io/hyperi-ci/commit/6dc8038386096ef206b9016ff1c49f9d8bbbbbe4))
* **rust:** keep the test record when a runner is lost ([8ce6064](https://github.com/hyperi-io/hyperi-ci/commit/8ce6064a998c4f666920502a8d2621c4c50c682f)), closes [#1294](https://github.com/hyperi-io/hyperi-ci/issues/1294), references [rhysd/actionlint#694](https://github.com/rhysd/actionlint/issues/694)
* **rust:** ship crate licences in a binding's wheels ([5982049](https://github.com/hyperi-io/hyperi-ci/commit/5982049aa4ece4aa0dd5ca6212aa18ef611a9e1a))
* **rust:** update Kani to 0.69.0 ([931651d](https://github.com/hyperi-io/hyperi-ci/commit/931651d34e8e2faec801fd2390e9b5c8e79793b8))

## [2.17.86](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.85...v2.17.86) (2026-12-29)

### Bug Fixes

* **deps:** update actions/setup-node action to v7.2.0 ([32f605e](https://github.com/hyperi-io/hyperi-ci/commit/32f605eb5556ad020651e89cf4338fbbd8ba223d))
* **release:** name release commands in messages ([a63f49d](https://github.com/hyperi-io/hyperi-ci/commit/a63f49de4e576b9fdd37dd76619d2f481598225e))
* **rust:** add an action that uploads the test record ([f9eeaeb](https://github.com/hyperi-io/hyperi-ci/commit/f9eeaebb8621068130f80117ee1feedd5ac21c13)), references [#1294](https://github.com/hyperi-io/hyperi-ci/issues/1294)
* **rust:** name the running tests in the memory watch ([ed96fcd](https://github.com/hyperi-io/hyperi-ci/commit/ed96fcd0c3a5263a4de3a6b27ee597f129241cbe)), references [#1294](https://github.com/hyperi-io/hyperi-ci/issues/1294)

## [2.17.85](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.84...v2.17.85) (2026-12-28)

### Bug Fixes

* **deps:** bump drifted pins (versions-audit) ([a8507eb](https://github.com/hyperi-io/hyperi-ci/commit/a8507eb647817fcb0d351ec2eb36cbd100e72bf2))
* **deps:** update 16 locked packages ([7bdef16](https://github.com/hyperi-io/hyperi-ci/commit/7bdef164ca84614cd2be723848ec0634362ecc04))
* **release:** update the commit-parsing preset to 10.4.3 ([18f83a5](https://github.com/hyperi-io/hyperi-ci/commit/18f83a5564f0fe046aaa6f3c6e36c923d322f43c))

## [2.17.84](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.83...v2.17.84) (2026-12-28)

### Bug Fixes

* **ci:** read every upstream in the versions audit ([3c51a53](https://github.com/hyperi-io/hyperi-ci/commit/3c51a53b57785646c5e3af3540b48fa6fd47bb5e))
* **ci:** stop the weekly audits failing on noise ([dbed763](https://github.com/hyperi-io/hyperi-ci/commit/dbed7630bb99b7e88bfdb727612745cec5e033ab))
* **labels:** count only minors against next-minor ([2629c55](https://github.com/hyperi-io/hyperi-ci/commit/2629c5529b8bf69ae7e20cca6172de1aabe345b4))

## [2.17.83](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.82...v2.17.83) (2026-12-27)

### Bug Fixes

* **ci:** run Node jobs on Node 26 by default ([2e21b78](https://github.com/hyperi-io/hyperi-ci/commit/2e21b784a817cb6adf89d33cea30c52330890e00))
* **container:** pull digest-pinned base images from the GHCR mirror ([eb52cf5](https://github.com/hyperi-io/hyperi-ci/commit/eb52cf53de3828cfc2ff940c9838efd8c5abab0e))
* **deps:** bump 14 CI tools and 6 GitHub actions ([62c6eb0](https://github.com/hyperi-io/hyperi-ci/commit/62c6eb07fd6eea88e1dbe101093b31ded32c8f82))
* **deps:** lock scalo 2.32.58 and grippo 0.5.12 ([858ca88](https://github.com/hyperi-io/hyperi-ci/commit/858ca88265be2ff93860c92c9835c91fcff3c865))
* **iac:** fetch the Kubernetes schemas with git at a pinned commit ([1b9a311](https://github.com/hyperi-io/hyperi-ci/commit/1b9a311a83bdde4b216c999c79ac2d22b6deb876))
* **mirror:** skip images a manifest never pulls ([f42bac4](https://github.com/hyperi-io/hyperi-ci/commit/f42bac4af11ac2f12416b2b16d241e797d66c485))
* **quality:** drop the droast Dockerfile check ([bb03d32](https://github.com/hyperi-io/hyperi-ci/commit/bb03d32cc216fd0d322623081edd4783d24b5773))
* **release:** stop a release run when release.enabled is false ([eaab69a](https://github.com/hyperi-io/hyperi-ci/commit/eaab69a1827608caf5aaf89dfbf6599b71f462d8)), references [#791](https://github.com/hyperi-io/hyperi-ci/issues/791)

## [2.17.82](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.81...v2.17.82) (2026-12-26)

### Bug Fixes

* **actionlint:** accept GitHub-hosted runner labels ([b8f0590](https://github.com/hyperi-io/hyperi-ci/commit/b8f059057d8938ce02427c72d3033d606799d34b))
* **check:** run the quality gates on a repo with no language ([ee0a2db](https://github.com/hyperi-io/hyperi-ci/commit/ee0a2dbbc72a1d7e07e4c04de5e4c10260d2b6eb))
* **iac:** retry a schema download that kubeconform gave up on ([3ab8fde](https://github.com/hyperi-io/hyperi-ci/commit/3ab8fde5b643d918771a260caba5e994e7d3ba42))
* **init:** say hyperi-ci did not start in the commit hook ([1c0699d](https://github.com/hyperi-io/hyperi-ci/commit/1c0699d75a19fbed7e11c93f8b213c77b6af2a49))

## [2.17.81](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.80...v2.17.81) (2026-12-26)

### Bug Fixes

* **typescript:** install Corepack when Node has none ([9d2e19b](https://github.com/hyperi-io/hyperi-ci/commit/9d2e19bf29849f329bf5c740e324e23cdf778e0e)), closes [#1273](https://github.com/hyperi-io/hyperi-ci/issues/1273)

## [2.17.80](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.79...v2.17.80) (2026-12-26)

### Bug Fixes

* **init:** let a push through when hyperi-ci isn't installed ([d4a541e](https://github.com/hyperi-io/hyperi-ci/commit/d4a541e9f8d4d471ef0d03130c762b9f621c846c))
* **quality:** fail a check when its tool's output can't be read ([d0abd82](https://github.com/hyperi-io/hyperi-ci/commit/d0abd82c994c1e59ec7815d019f4d14f394aa71b))
* **quality:** resolve a compose file from the repo root ([3c2a4dd](https://github.com/hyperi-io/hyperi-ci/commit/3c2a4dd682fcc3a887d3476e108f85c5360fd535))
* **rust:** say which rustdoc warnings were found ([82fa90a](https://github.com/hyperi-io/hyperi-ci/commit/82fa90acbcbf11f3fc03e2d8330eb415574a5d39))

## [2.17.79](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.78...v2.17.79) (2026-12-26)

### Bug Fixes

* **bench:** read a header-only performance.tsv as no baseline ([123afb4](https://github.com/hyperi-io/hyperi-ci/commit/123afb47fcbef54bdc24f3afd712a977dc6b8ba9))
* check outside pull request messages and titles ([290dc53](https://github.com/hyperi-io/hyperi-ci/commit/290dc53dd84c345bea879a16c903a954daaf6af8))
* **ci:** run CI in forks ([077ee22](https://github.com/hyperi-io/hyperi-ci/commit/077ee226ac0a7405d4dfa7e795ace71ac9908a06))
* **config:** let repos raise six timeouts and retry counts ([707fa05](https://github.com/hyperi-io/hyperi-ci/commit/707fa05d27ed5e1ce74c76f5e27271f9e1baea67))
* **deps:** move domutils to 4.1.2 in the docs tools ([e4c987e](https://github.com/hyperi-io/hyperi-ci/commit/e4c987e4d9c6b4d81a18b91a66ccb4385f9012e8))
* **init:** keep HyperI files out of other repos ([a3eff5b](https://github.com/hyperi-io/hyperi-ci/commit/a3eff5bc6f26b7a5fe4583282460f1bf50e5cf36))
* **init:** let a commit through when its hook can't fetch hyperi-ci ([32c624a](https://github.com/hyperi-io/hyperi-ci/commit/32c624a4a7afcd1a693278ec31731dac94fdb149))
* **release:** match semantic-release breaking change markers ([9f390ec](https://github.com/hyperi-io/hyperi-ci/commit/9f390ec6ac1bad5f9dd71a9e8683ae50786c1e0d)), references [#1215](https://github.com/hyperi-io/hyperi-ci/issues/1215)
* **release:** tag releases with semantic-release 26 ([80f1383](https://github.com/hyperi-io/hyperi-ci/commit/80f138326c16449f5c12780955f0cecd93ee1205)), closes [#1169](https://github.com/hyperi-io/hyperi-ci/issues/1169)
* **security:** stop a merged config change from leaking a token or a file ([2c36a32](https://github.com/hyperi-io/hyperi-ci/commit/2c36a32236086a854ddaacf7dcea0f4a8b71d86d))

## [2.17.78](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.77...v2.17.78) (2026-12-25)

### Bug Fixes

* **quality:** run the same local checks on a fresh machine ([606f5fa](https://github.com/hyperi-io/hyperi-ci/commit/606f5fa69bac22ff4fa6bbc14fadccc025c500b0))
* **rust:** publish the crates a binary workspace names ([4a6ff9c](https://github.com/hyperi-io/hyperi-ci/commit/4a6ff9cff89d76a430e1c62f1fa21a2656b426c1))
* **test:** say when pytest-cov is missing ([ea00f3e](https://github.com/hyperi-io/hyperi-ci/commit/ea00f3e41404d2465f6b6dce6316163da8266dd9))

## [2.17.77](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.76...v2.17.77) (2026-12-24)

### Bug Fixes

* **ci:** read the right release in the interface gate ([06a8ffe](https://github.com/hyperi-io/hyperi-ci/commit/06a8ffe4dcf90ec89815f29410e0c4f1f9aa703a))
* **config:** let an env variable name a key with an underscore ([0d9fa19](https://github.com/hyperi-io/hyperi-ci/commit/0d9fa1951e80a57a7fd1656fc03c74f6f619cbee))
* **deps:** drop the Intel macOS sccache and protoc ([4eaa6e8](https://github.com/hyperi-io/hyperi-ci/commit/4eaa6e83bfc7079fccf2141dca038343584760f9))
* **quality:** run opt-in clippy on beta Rust on scheduled runs ([e3049a4](https://github.com/hyperi-io/hyperi-ci/commit/e3049a4d15f424a8dd4aedb05846f8ed022e1e61))
* **quality:** stop warning about CI's own tool pins ([46f96ac](https://github.com/hyperi-io/hyperi-ci/commit/46f96ace272f591d72b5bb8004b3b764ace2c841))
* **tls:** use scalo's public-web profile for fetches ([709016a](https://github.com/hyperi-io/hyperi-ci/commit/709016ae4214ca6d05a9874b01006fc6f15de21b))

## [2.17.76](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.75...v2.17.76) (2026-12-24)

### Bug Fixes

* **container:** keep HyperI's name off fork images ([a056107](https://github.com/hyperi-io/hyperi-ci/commit/a056107dd5a6225231716af4c36e3cd525bfe15b)), closes [#441](https://github.com/hyperi-io/hyperi-ci/issues/441)
* **deps:** bump 14 CI tool versions ([e9450c4](https://github.com/hyperi-io/hyperi-ci/commit/e9450c4ae2feba4a86f84d5007f98adfffb09bfd))
* **quality:** accept our own crates in the Rust licence check ([6ce0abe](https://github.com/hyperi-io/hyperi-ci/commit/6ce0abe379e6c0ed9302555294061671ac0ea3b3))

## [2.17.75](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.74...v2.17.75) (2026-12-24)

### Bug Fixes

* **bench:** build each revision's own binary for the bench table ([c98360f](https://github.com/hyperi-io/hyperi-ci/commit/c98360ffec6d9e8a05c0d709df5b27ce5a04f9fc))

## [2.17.74](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.73...v2.17.74) (2026-12-24)

### Bug Fixes

* **ci:** retry the image mirror's network checks ([0832e75](https://github.com/hyperi-io/hyperi-ci/commit/0832e75ccc00617e064af65567cd0ab2d77d835f))
* **quality:** keep blocked-word places out of public CI logs ([8353af0](https://github.com/hyperi-io/hyperi-ci/commit/8353af05d85c7712385839754cff94443eba388b))
* **release:** give a stack hotfix its release name ([2845c17](https://github.com/hyperi-io/hyperi-ci/commit/2845c1789414f2a8e4976e588ed3116abb40a92e))
* **release:** log a dropped apk-tools pin as info ([55c36b3](https://github.com/hyperi-io/hyperi-ci/commit/55c36b33d086441e8f49d506b478f60f02bff550))
* **rust:** keep the bench host's name out of the reads file ([54c9f0c](https://github.com/hyperi-io/hyperi-ci/commit/54c9f0c80b71b4dc7bf15eb61bd8313cf2e4a852))

## [2.17.73](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.72...v2.17.73) (2026-12-23)

### Bug Fixes

* **ci:** check workflow calls against the published CLI ([33e95cd](https://github.com/hyperi-io/hyperi-ci/commit/33e95cd88567eecf1adef0fa065239cef0469130))
* **ci:** exempt grippo from the CLI install cooldown ([8414ab1](https://github.com/hyperi-io/hyperi-ci/commit/8414ab13aa7212cb7b8edee8b7056ea131df0ee8))
* **ci:** keep the fleet sweep's canary wait inside its token ([6cbc130](https://github.com/hyperi-io/hyperi-ci/commit/6cbc1309556dede252c00dfbd5ccf1e8ff5f2b13))
* **ci:** run the chart tests on macOS with the pinned helm ([825e694](https://github.com/hyperi-io/hyperi-ci/commit/825e694ca6b3137987265286ca52f726446829d5)), closes [#1207](https://github.com/hyperi-io/hyperi-ci/issues/1207)
* **ci:** run the gofmt tests on macOS ([f641707](https://github.com/hyperi-io/hyperi-ci/commit/f6417079f05b5360f204dcc7722de0ecdb5330c7))
* **config:** stop reading the old destination keys ([d70971b](https://github.com/hyperi-io/hyperi-ci/commit/d70971b7344b2605bdb9fb8ffc9b5eccff931c33)), closes [#151](https://github.com/hyperi-io/hyperi-ci/issues/151)
* **docs:** correct how a major ships and who owns the release config ([25efe4e](https://github.com/hyperi-io/hyperi-ci/commit/25efe4e8d0ad461a6f4ff2abbaa6ed16dc5770f8))
* **iac:** copy the modules a tofu test calls ([109f39d](https://github.com/hyperi-io/hyperi-ci/commit/109f39dcbc9365c083c4656f9455baa84b280aa9))
* **iac:** fail on a compose file that isn't valid YAML ([830fcdf](https://github.com/hyperi-io/hyperi-ci/commit/830fcdfb06adb7636cebe72ebf0a468ecad4e2b6)), closes [#791](https://github.com/hyperi-io/hyperi-ci/issues/791)
* **iac:** say when a lint-iac check never ran ([dc1caff](https://github.com/hyperi-io/hyperi-ci/commit/dc1caff962bd24f54ac0dfa2f552e1ddeabc1f1b)), closes [#1188](https://github.com/hyperi-io/hyperi-ci/issues/1188)
* **init:** pass publish credentials only where read ([187f646](https://github.com/hyperi-io/hyperi-ci/commit/187f646cd0f064462faf6370578c1708c0fd9578)), closes [#934](https://github.com/hyperi-io/hyperi-ci/issues/934)
* **init:** show the BUSL licence in the badge row ([adfef32](https://github.com/hyperi-io/hyperi-ci/commit/adfef3251627fb57855b9ced551541e2eabfcc82))
* **licences:** list headers under the HyperSec name in a migration ([34ebf8a](https://github.com/hyperi-io/hyperi-ci/commit/34ebf8aaa47fe9b573dcd3fe39810912f9fccba8)), closes [#919](https://github.com/hyperi-io/hyperi-ci/issues/919)
* **linux-repo:** sign SHA384SUMS as well as SHA256SUMS ([f3b2c9b](https://github.com/hyperi-io/hyperi-ci/commit/f3b2c9bc1a8c392c34aba18042f4ce5f72ea3b9f))
* **linux-repo:** stop a publish deleting its index ([aff67af](https://github.com/hyperi-io/hyperi-ci/commit/aff67af9b693122f328f9e2b2aa1918486b8b83a))
* **python:** test the highest of several lower bounds ([e9a3b54](https://github.com/hyperi-io/hyperi-ci/commit/e9a3b5423d9dc6aa79a1f3bbefac4613bf0aa0b5))
* **quality:** use project Python and repo location ([fab3676](https://github.com/hyperi-io/hyperi-ci/commit/fab36764527ce93d8a83cd29d7a71c1490098789))
* **release:** show an optional release name on the GitHub release ([66b07c5](https://github.com/hyperi-io/hyperi-ci/commit/66b07c594aece16a33aec0202f4589de25d5ba8d))
* **release:** tag npm prereleases, check PyPI files ([d6dc6c4](https://github.com/hyperi-io/hyperi-ci/commit/d6dc6c412038b35335dc51f93dd21631d6cb12a5))
* **rust:** apply three missing bench verdict rules ([55baed7](https://github.com/hyperi-io/hyperi-ci/commit/55baed7fc41fbb4f26fa76e82fd698ef7174148f))
* **rust:** leave the runner image's SCCACHE_DIR alone on ARC ([8ec6c44](https://github.com/hyperi-io/hyperi-ci/commit/8ec6c444c7a55a81e2afd58dfe7fd9bc36f1e5b2))
* **rust:** run every bench side from one path ([4108e02](https://github.com/hyperi-io/hyperi-ci/commit/4108e02ac18e214b8022b86008eaa6cb50abcd8f))
* **rust:** settle build-mule bench rows whose job held the lease ([6a90c3b](https://github.com/hyperi-io/hyperi-ci/commit/6a90c3bc3f64f38a42f7a86f12a35b9f6e7d23e3))
* **rust:** stamp a binding's pin on the crate it wraps ([ebe968f](https://github.com/hyperi-io/hyperi-ci/commit/ebe968faa293878eeb315b8a56f3fa71e200824d)), closes [#1126](https://github.com/hyperi-io/hyperi-ci/issues/1126)
* **tests:** stop two tests failing on a loaded host ([60dc67c](https://github.com/hyperi-io/hyperi-ci/commit/60dc67c5268c82110a8658dbc28c54c181b47297)), closes [#704](https://github.com/hyperi-io/hyperi-ci/issues/704) [#831](https://github.com/hyperi-io/hyperi-ci/issues/831)
* **typescript:** keep --coverage off Playwright ([f140175](https://github.com/hyperi-io/hyperi-ci/commit/f1401750c341a75409f9c82475c3763e99f7f684))

## [2.17.72](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.71...v2.17.72) (2026-12-21)

### Bug Fixes

* **quality:** report files semgrep skips when its rules time out ([447d364](https://github.com/hyperi-io/hyperi-ci/commit/447d364e7274fac84ebdd1b067fcf5c611b44856))

## [2.17.71](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.70...v2.17.71) (2026-12-20)

### Bug Fixes

* **log:** keep hyperi-ci's log text on scalo 2.32.47 ([b184ad0](https://github.com/hyperi-io/hyperi-ci/commit/b184ad099aef70fc1777206241f042f3c30433e9))

## [2.17.70](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.69...v2.17.70) (2026-12-20)

### Bug Fixes

* **rust:** make a bench bundle run on any host ([ec84e39](https://github.com/hyperi-io/hyperi-ci/commit/ec84e3908dd2208cc7fd6d042f0c1c4ea4c06545))

## [2.17.69](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.68...v2.17.69) (2026-12-20)

### Bug Fixes

* **rust:** keep sccache's server up for the whole hosted stage ([c4eec1d](https://github.com/hyperi-io/hyperi-ci/commit/c4eec1d7ff44d569f1d316b39140fb081a9f33d4))
* **rust:** read rustdoc's output without colour codes ([155149b](https://github.com/hyperi-io/hyperi-ci/commit/155149b179d6b3e191b47a3d130dec1d814764ec))

## [2.17.68](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.67...v2.17.68) (2026-12-20)

### Bug Fixes

* **rust:** cache compiles with sccache on GitHub-hosted runners ([fc3236b](https://github.com/hyperi-io/hyperi-ci/commit/fc3236baafff916452c8fd29ba1bce320fc88c75)), closes [#1204](https://github.com/hyperi-io/hyperi-ci/issues/1204) [#1204](https://github.com/hyperi-io/hyperi-ci/issues/1204)

## [2.17.67](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.66...v2.17.67) (2026-12-20)

### Bug Fixes

* **quality:** honour merrow's per-diagram accept in diagram-check ([448d4b5](https://github.com/hyperi-io/hyperi-ci/commit/448d4b5fea012db9ed528f253d781048f775033f))

## [2.17.66](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.65...v2.17.66) (2026-12-19)

### Bug Fixes

* **rust:** lint bench crates that default-members leaves out ([312ce19](https://github.com/hyperi-io/hyperi-ci/commit/312ce19dad0952e69a0e3cf00b0870bd003ecc97))

## [2.17.65](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.64...v2.17.65) (2026-12-19)

### Bug Fixes

* **quality:** flag a commit-msg hook pinned to an old Python ([b6e061a](https://github.com/hyperi-io/hyperi-ci/commit/b6e061a28a9b9fbdaf0e0378f88e877e374ae404))

## [2.17.64](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.63...v2.17.64) (2026-12-19)

### Bug Fixes

* **init:** keep a tuned config on --force, add --only ([00a893c](https://github.com/hyperi-io/hyperi-ci/commit/00a893c63232bf660bdbd1c52c788279ed4f1461))

## [2.17.63](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.62...v2.17.63) (2026-12-19)

### Bug Fixes

* **ci:** skip quality and test on a docs-only pull request ([d90e8ca](https://github.com/hyperi-io/hyperi-ci/commit/d90e8cae26b59c873aab85267f8b17fe86119821)), closes [#96](https://github.com/hyperi-io/hyperi-ci/issues/96)
* **quality:** render diagrams on main pushes and releases ([2b343b2](https://github.com/hyperi-io/hyperi-ci/commit/2b343b2953eb30c6386af524a30a3bf3d952842d))
* **rust:** floor builds by default when Cargo.lock has scalo ([58425ee](https://github.com/hyperi-io/hyperi-ci/commit/58425ee5e9048db427f12f9cb5c14436bba4c09f))

## [2.17.62](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.61...v2.17.62) (2026-12-19)

### Bug Fixes

* **check:** validate only the branch's own commits locally ([b32abdb](https://github.com/hyperi-io/hyperi-ci/commit/b32abdb49d74dec37e7dda51e74943d2a90291cd))

## [2.17.61](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.60...v2.17.61) (2026-12-19)

### Bug Fixes

* **docs:** lint diagrams with merrow 0.1.14 ([e8cd4ca](https://github.com/hyperi-io/hyperi-ci/commit/e8cd4ca3b169ff2cd6750e326c152f3eabffed04))

## [2.17.60](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.59...v2.17.60) (2026-12-19)

### Bug Fixes

* **config:** read OpenBao's address from org variables ([f109453](https://github.com/hyperi-io/hyperi-ci/commit/f109453f88a1c8b580fdb470854f1c761776fd35))
* **init:** drop the OpenSSF Scorecard badge ([0c245b3](https://github.com/hyperi-io/hyperi-ci/commit/0c245b3fe4c12d3961d035de6aa90150097099fd))
* **quality:** run checkov on Python 3.14 ([bf79c97](https://github.com/hyperi-io/hyperi-ci/commit/bf79c97e4dbb501811320b6ea35aaefb6de3895e))
* **rust:** name the floor fixes that work without scalo ([2c7822d](https://github.com/hyperi-io/hyperi-ci/commit/2c7822d652f5d38ffe203935cf5415eb5c9c109b))
* **rust:** run Kani proofs for repos that have harnesses ([4d2a643](https://github.com/hyperi-io/hyperi-ci/commit/4d2a643863a9236b106d06fe1c3e7880258aebe2))

## [2.17.59](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.58...v2.17.59) (2026-12-18)

### Bug Fixes

* **ci:** install the IaC tools for the Linux test leg ([ec97d48](https://github.com/hyperi-io/hyperi-ci/commit/ec97d48fcd108f1fcadb2ee8b0ecc48a918660a7))
* **ci:** warn when the CI tools App key is missing ([a511295](https://github.com/hyperi-io/hyperi-ci/commit/a511295a94216a74872f01135e516eed6c39bc87))
* **describe:** take the hero text from .hyperi-ci.yaml description ([d3ebaec](https://github.com/hyperi-io/hyperi-ci/commit/d3ebaec8ada064c46822eb26249c34ddf399c2d1))
* **docs:** bring the docs diagrams to the diagram standard ([1b99b1a](https://github.com/hyperi-io/hyperi-ci/commit/1b99b1abc2070824bd4b38f03664fafc8d6520c7))
* **docs:** redraw the docs diagrams to fit the page ([47b1270](https://github.com/hyperi-io/hyperi-ci/commit/47b1270b4233b75348950d90a40d042c24aadf3a))
* **gate:** stop the log scrubber redacting the failed gates ([2344934](https://github.com/hyperi-io/hyperi-ci/commit/2344934e11d616a6e8385f3f56a7363c266f1003))
* **quality:** mark the apk Q1 SHA-1 check for semgrep ([d0e380c](https://github.com/hyperi-io/hyperi-ci/commit/d0e380c474682ece75572139d88573d82b1e03b8))

## [2.17.58](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.57...v2.17.58) (2026-12-18)

### Bug Fixes

* stop routine CI noise on ARC pods and non-Linux builds ([952e25e](https://github.com/hyperi-io/hyperi-ci/commit/952e25e37c8207647c468fdffb1d81b0f15ed36a))

## [2.17.57](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.56...v2.17.57) (2026-12-18)

### Bug Fixes

* **linux-repo:** fall back when Alpine drops the apk pin ([1fac559](https://github.com/hyperi-io/hyperi-ci/commit/1fac55946146597403a2fcbe46027c2bd5cfa815))

## [2.17.56](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.55...v2.17.56) (2026-12-17)

### Bug Fixes

* **linux-repo:** pin apk-tools-static 3.0.12-r0 ([b24af21](https://github.com/hyperi-io/hyperi-ci/commit/b24af212cb00de02bd28051af4a8b058946a1a1a))

## [2.17.55](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.54...v2.17.55) (2026-12-17)

### Bug Fixes

* **init:** write the README badge row ([204a211](https://github.com/hyperi-io/hyperi-ci/commit/204a211b5fa126699c1281a013a1efcfd321a551))
* **licenses:** skip the target licence in migrate leftovers ([314a6d7](https://github.com/hyperi-io/hyperi-ci/commit/314a6d7e85fa68dde707ec093d8478f1c8eff89b))
* limit --no-ci to main and beta, drop Intel macOS Go builds ([c43c8ab](https://github.com/hyperi-io/hyperi-ci/commit/c43c8ab5a6b57371f14e47201c83aa2f76b2ecd4))
* **rust:** run doctests and limit cache saves ([b3d287c](https://github.com/hyperi-io/hyperi-ci/commit/b3d287ce7394529e1ed1fffc34a29c88e524c554))
* skip reused pids in the memory watch, name the Python reinstall ([bde8544](https://github.com/hyperi-io/hyperi-ci/commit/bde854400d2edbaf653820eff6ba97867e5ff63a))

## [2.17.54](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.53...v2.17.54) (2026-12-17)

### Bug Fixes

* **rust:** use jemalloc on Linux targets only ([6204605](https://github.com/hyperi-io/hyperi-ci/commit/62046050650b74c7394d4590b7777a1362d685dc))
* **test:** watch memory on free runners by default ([ab8351a](https://github.com/hyperi-io/hyperi-ci/commit/ab8351a11126caa4d2b441b5ba9eb266de28791f))

## [2.17.53](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.52...v2.17.53) (2026-12-13)

### Bug Fixes

* **bench:** accept either harness crate name ([94fb38a](https://github.com/hyperi-io/hyperi-ci/commit/94fb38a4462127e811e446f220e87c29a74fd412))

## [2.17.52](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.51...v2.17.52) (2026-12-13)

### Bug Fixes

* **licenses:** set license rules for migrated Rust crates ([6ccf706](https://github.com/hyperi-io/hyperi-ci/commit/6ccf7060a69d3dba4afac751944700e1d96d6779)), closes [#1121](https://github.com/hyperi-io/hyperi-ci/issues/1121)

## [2.17.51](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.50...v2.17.51) (2026-12-12)

### Bug Fixes

* **bench:** take the cold flag from the inventory ([221d366](https://github.com/hyperi-io/hyperi-ci/commit/221d3663363fe1df76a08de917e2aee7d11bdc3e))

## [2.17.50](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.49...v2.17.50) (2026-12-12)

### Bug Fixes

* **bench:** regrow cold arms, mark below_floor ([6d4cc94](https://github.com/hyperi-io/hyperi-ci/commit/6d4cc9460041da560c179e14ce92588577d3cc37))

## [2.17.49](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.48...v2.17.49) (2026-12-12)

### Bug Fixes

* **bench:** skip baseline for unconfirmed runs ([f3df4a8](https://github.com/hyperi-io/hyperi-ci/commit/f3df4a8fb88631c575d45b26cc6c0ea8291f66b5))

## [2.17.48](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.47...v2.17.48) (2026-12-12)

### Bug Fixes

* **bench:** drop unconfirmed floors ([8fb6af5](https://github.com/hyperi-io/hyperi-ci/commit/8fb6af5cc3751c12c084bfe26fb48804d3d7f514))
* **bench:** fail diagnosis runs before verdicts ([f1c0981](https://github.com/hyperi-io/hyperi-ci/commit/f1c098198a3137d28b064d839c59c53b35248e40))

## [2.17.47](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.46...v2.17.47) (2026-12-12)

### Bug Fixes

* **bench:** leave a run unconfirmed when counts differ by over 256 ([46c06e1](https://github.com/hyperi-io/hyperi-ci/commit/46c06e155152a9ff3b40baffa20b78570849498b))

## [2.17.46](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.45...v2.17.46) (2026-12-12)

### Bug Fixes

* **bench:** leave a run unconfirmed when the proof is missing ([4b9ea28](https://github.com/hyperi-io/hyperi-ci/commit/4b9ea287b66cae70d0db572ca8b9e924de374b63))
* **test:** make the memory watch's refault minimum a setting ([6281ca6](https://github.com/hyperi-io/hyperi-ci/commit/6281ca6bcb7912375332a0579e6aa74fab9be999))

## [2.17.45](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.44...v2.17.45) (2026-12-12)

### Bug Fixes

* **bench:** filter reruns, feature sets, threads ([7a7e59d](https://github.com/hyperi-io/hyperi-ci/commit/7a7e59d886053f8715e45d87c67a6ccf0f45cb87))
* **bench:** read the counter floor from the harness proof ([e785f9c](https://github.com/hyperi-io/hyperi-ci/commit/e785f9c604ab85a3929e727e6e8f717eaf9a9cf0))
* **bench:** sum cold arm reads across processes ([5345a99](https://github.com/hyperi-io/hyperi-ci/commit/5345a998a27f3aca85d08f46655799645dd33b7e))
* **bench:** wait for low host load after build ([5556094](https://github.com/hyperi-io/hyperi-ci/commit/5556094d80e7bb386df9e8a6806bb64e0b2bcd41))

## [2.17.44](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.43...v2.17.44) (2026-12-12)

### Bug Fixes

* **bench:** compare equivalent outputs and raise the build floor ([c6d6a49](https://github.com/hyperi-io/hyperi-ci/commit/c6d6a49cbe8c34ab4e7e48d12636ae08162545f7))
* **bench:** give each arm whole, net and sink rows ([9a71437](https://github.com/hyperi-io/hyperi-ci/commit/9a71437d39b2e44ead6758dc99952390c7087a62))
* **bench:** mark the bundle extract as filtered for semgrep ([278c570](https://github.com/hyperi-io/hyperi-ci/commit/278c57057870eca97e9aaae70af50816b4b8119f))
* **bench:** recheck deltas near the build floor ([7871f7e](https://github.com/hyperi-io/hyperi-ci/commit/7871f7e26e80b37664b6acb4a52612927a6daac1))
* **bench:** record run provenance in the baseline TSV ([6176081](https://github.com/hyperi-io/hyperi-ci/commit/61760811221e2f36b280f5e066add781504a158d)), closes [#1139](https://github.com/hyperi-io/hyperi-ci/issues/1139) [#1751](https://github.com/hyperi-io/hyperi-ci/issues/1751) [#1613](https://github.com/hyperi-io/hyperi-ci/issues/1613) [#1144](https://github.com/hyperi-io/hyperi-ci/issues/1144)
* **bench:** stop warm work counting as a win ([19b6bfb](https://github.com/hyperi-io/hyperi-ci/commit/19b6bfbefd2752a39817af9c400e0427ccd09744))
* **bench:** treat a missing floor as inconclusive ([c250dc7](https://github.com/hyperi-io/hyperi-ci/commit/c250dc716d4ff1eb9813f63abf6f4f2dcbe410bf))
* clear the three type errors on main ([ffe745c](https://github.com/hyperi-io/hyperi-ci/commit/ffe745c1522bab08e5f207692020a63698a64719))

## [2.17.43](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.42...v2.17.43) (2026-12-12)

### Bug Fixes

* **bench:** check host, expected digest and schedule on reuse ([e975e7f](https://github.com/hyperi-io/hyperi-ci/commit/e975e7f3b64df3158451c67cf072c9ffae60ee1e))
* **bench:** compare the host each side ran on ([6cc182f](https://github.com/hyperi-io/hyperi-ci/commit/6cc182f8ec47c76e873cd2f39ad134590ccf9db5))
* **bench:** handle a side whose harness writes no cpus ([1f9f20e](https://github.com/hyperi-io/hyperi-ci/commit/1f9f20e9448b8ae717b50aec675c021dfae6fbe6))
* **bench:** label a moved selection as a new baseline ([a35f883](https://github.com/hyperi-io/hyperi-ci/commit/a35f883ac9d45957e17879a811b2d534b8946b85))
* **quality:** lint Linux-only bench arms with clippy ([410e284](https://github.com/hyperi-io/hyperi-ci/commit/410e28441ab31bfd7049234a462c87c460a7bf06))

## [2.17.42](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.41...v2.17.42) (2026-12-12)

### Bug Fixes

* **bench:** check each read against its pinned CPU ticks ([6810c79](https://github.com/hyperi-io/hyperi-ci/commit/6810c79afa9dae4c1df47e724bd3f2696d8bf401))

## [2.17.41](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.40...v2.17.41) (2026-12-12)

### Bug Fixes

* **bench:** build each side from one effective lockfile ([d1b8e1f](https://github.com/hyperi-io/hyperi-ci/commit/d1b8e1f934f89526760fa6b0011d3598fc6105c7))

## [2.17.40](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.39...v2.17.40) (2026-12-12)

### Bug Fixes

* **test:** stop the memory watch on swap thrash ([77d12b3](https://github.com/hyperi-io/hyperi-ci/commit/77d12b38fb3b81e874b711f66ce5f614b11e1b8e))

## [2.17.39](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.38...v2.17.39) (2026-12-12)

### Bug Fixes

* **bench:** fail a gungraun source with no benchmark ([ca4290f](https://github.com/hyperi-io/hyperi-ci/commit/ca4290fa84f53dd8ba1221b3a5565f5a1db90aac))
* **bench:** gate each arm on the committed noise floor ([e4ec49a](https://github.com/hyperi-io/hyperi-ci/commit/e4ec49ac098615df7c2292f6bc56a70b9f90f573))
* **bench:** read each target's inventory and compare digests ([af7830f](https://github.com/hyperi-io/hyperi-ci/commit/af7830f78f16a6ba52dfd7ef4a6e0df1403dac9a))
* **bindings:** refresh a binding lock after release stamping ([77136f3](https://github.com/hyperi-io/hyperi-ci/commit/77136f39d4fd1dbfc5215982224e0763920d229a))

## [2.17.38](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.37...v2.17.38) (2026-12-12)

### Bug Fixes

* **bench:** join gungraun counts to inventory ids ([965a1af](https://github.com/hyperi-io/hyperi-ci/commit/965a1af62d84447549ae0dc53a39541392258e97))

## [2.17.37](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.36...v2.17.37) (2026-12-12)

### Bug Fixes

* **build:** build Python bindings with --locked ([1c89f14](https://github.com/hyperi-io/hyperi-ci/commit/1c89f14c2e29dc01d7d33d3b1aafdfe1c6a183cf))

## [2.17.36](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.35...v2.17.36) (2026-12-12)

### Bug Fixes

* **quality:** report stale Cargo.lock files ([0b7fe9b](https://github.com/hyperi-io/hyperi-ci/commit/0b7fe9b574030b7a480d5e48fae835bf1ee0566a))
* **quality:** run the project's locked ty ([cb6e74d](https://github.com/hyperi-io/hyperi-ci/commit/cb6e74d5047b1a10572922ac38c21c212be9dd4c))
* **quality:** warn on cfg-if and itoa ([91ff819](https://github.com/hyperi-io/hyperi-ci/commit/91ff819ac123380d53ebea1f5783de9ad76f75f8))

## [2.17.35](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.34...v2.17.35) (2026-12-12)

### Bug Fixes

* **deps:** bump drifted pins (versions-audit) ([#874](https://github.com/hyperi-io/hyperi-ci/issues/874)) ([8ac62a5](https://github.com/hyperi-io/hyperi-ci/commit/8ac62a5b0d24cc3350cccd9c343a30f413a97c44))
* **licenses:** rename inherited licence keys ([aaa9edc](https://github.com/hyperi-io/hyperi-ci/commit/aaa9edce998d4e1483c549ab1450a01a846898b4))
* **test:** read cargo-deny pin from versions.yaml ([8b1dee7](https://github.com/hyperi-io/hyperi-ci/commit/8b1dee75c5ffb8f63a20c226f7a874056958f1de)), closes [#874](https://github.com/hyperi-io/hyperi-ci/issues/874)

## [2.17.34](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.33...v2.17.34) (2026-12-11)

### Bug Fixes

* **bench:** check ABBA pairs and accept arm drops ([35d1d05](https://github.com/hyperi-io/hyperi-ci/commit/35d1d05b280077de7cfd47bc4f717ca9567da9b7)), closes [#1099](https://github.com/hyperi-io/hyperi-ci/issues/1099)
* **bench:** subtract sink reads and flag ungated arms ([607f8cb](https://github.com/hyperi-io/hyperi-ci/commit/607f8cbc8d9e40c86d991c52af4bcdaa6f406dad))
* **quality:** lint Rust examples with clippy ([a5c3158](https://github.com/hyperi-io/hyperi-ci/commit/a5c3158ccd554d427f4e688c641661e4a1f37564))

## [2.17.33](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.32...v2.17.33) (2026-12-11)

### Bug Fixes

* **bench:** add build floor, gungraun overlay and baseline write-back ([a5772c3](https://github.com/hyperi-io/hyperi-ci/commit/a5772c32d50c772af5529d1c3247179383d02c77)), closes [#1099](https://github.com/hyperi-io/hyperi-ci/issues/1099)
* **bench:** join gungraun by module path and check input fingerprints ([51ce668](https://github.com/hyperi-io/hyperi-ci/commit/51ce668a60f2cef87445253b904ed4a0ffcaf048))
* **ci:** retry negative-cases clones and PR creates after a GitHub 5xx ([0f15df5](https://github.com/hyperi-io/hyperi-ci/commit/0f15df57c84267badf7dec6f764bad812fce0884)), closes [#1105](https://github.com/hyperi-io/hyperi-ci/issues/1105)
* **container:** accept any per-arch binary when picking platforms ([a92ca30](https://github.com/hyperi-io/hyperi-ci/commit/a92ca30169cf68c44a341a5af5a3495e17091044)), closes [#1106](https://github.com/hyperi-io/hyperi-ci/issues/1106)

## [2.17.32](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.31...v2.17.32) (2026-12-11)

### Bug Fixes

* **rust:** build both bench revisions into one bundle ([290cdb2](https://github.com/hyperi-io/hyperi-ci/commit/290cdb2969d3b6b71690664f10189908a029cc02)), closes [#1099](https://github.com/hyperi-io/hyperi-ci/issues/1099)
* **rust:** compare a built bench bundle by arm ([57f65f8](https://github.com/hyperi-io/hyperi-ci/commit/57f65f87df9ccd9d35122efb3dce7605588bbe59)), closes [#1099](https://github.com/hyperi-io/hyperi-ci/issues/1099)
* **rust:** count criterion benchmark instructions with perf stat ([13d97d0](https://github.com/hyperi-io/hyperi-ci/commit/13d97d0b40fc8a59b725b4d3b119a1762b9ef6d1))
* **rust:** read the bench: block and BENCH_ROW lines ([025e8dc](https://github.com/hyperi-io/hyperi-ci/commit/025e8dcdfee1121f3b6f520490c1c5a51187d29d)), closes [#1099](https://github.com/hyperi-io/hyperi-ci/issues/1099)
* **rust:** reject partial bench results ([4118ba6](https://github.com/hyperi-io/hyperi-ci/commit/4118ba6a74cc38572c1d46ae8940c4130c0c8dcc))

## [2.17.31](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.30...v2.17.31) (2026-12-11)

### Bug Fixes

* **ci:** add the public-pool fixtures to the fleet ([61ff016](https://github.com/hyperi-io/hyperi-ci/commit/61ff016cf9e32691cbf456ff62e3290267bc1b48))
* **ci:** drop the ignored runner inputs ([c9a1d1e](https://github.com/hyperi-io/hyperi-ci/commit/c9a1d1ea815fca670d412ffd83d61a4607b55081))
* **init:** write CONTRIBUTING.md by classification ([afd5c40](https://github.com/hyperi-io/hyperi-ci/commit/afd5c403c2e7502fb4ec6d06584c1f37faec0a09)), closes [#1088](https://github.com/hyperi-io/hyperi-ci/issues/1088)
* **quality:** remove the DCO sign-off check ([1a92901](https://github.com/hyperi-io/hyperi-ci/commit/1a929012142b682dc8f047f97dac9508afbb6148))
* **rust:** honour the feature exclude list in the rustdoc gate ([ddc9e7e](https://github.com/hyperi-io/hyperi-ci/commit/ddc9e7e1c801486b67942d644d92c05dbc13cf19))
* **rust:** install the runner matching the workspace's gungraun version ([c3e6666](https://github.com/hyperi-io/hyperi-ci/commit/c3e66669c190000fefcbd7917fa92474b17eba9e))

## [2.17.30](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.29...v2.17.30) (2026-12-11)

### Bug Fixes

* **quality:** check DCO sign-offs on general-oss pull requests ([8c6a069](https://github.com/hyperi-io/hyperi-ci/commit/8c6a0697a52957de7352c80ffce6c19cf0ffaa10)), closes [#1087](https://github.com/hyperi-io/hyperi-ci/issues/1087)
* **quality:** skip GitHub App commits in the DCO check ([6d44c59](https://github.com/hyperi-io/hyperi-ci/commit/6d44c59d44f7e92ef4ad73b80c0a5f5cbda13d60))

## [2.17.29](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.28...v2.17.29) (2026-12-11)

### Bug Fixes

* **ci:** run public Linux jobs on Ubuntu 24.04 ([030ba87](https://github.com/hyperi-io/hyperi-ci/commit/030ba87669ab352edc7b7606b39d21b9dc370439))
* **quality:** flag workflow runners that skip the org map ([15477e1](https://github.com/hyperi-io/hyperi-ci/commit/15477e1de8752654c541cd57288729d083c62c1f))
* **quality:** give actionlint every runner-map label ([23b015b](https://github.com/hyperi-io/hyperi-ci/commit/23b015bef266ce5e6048eb368c792cbf9670a29b))
* **quality:** let quality.ignore skip workflows in runner rules ([f0efb13](https://github.com/hyperi-io/hyperi-ci/commit/f0efb138097e2f797ac61cd20ee095017a1af913))
* **quality:** split runner rules from the IaC cap ([c9d0f61](https://github.com/hyperi-io/hyperi-ci/commit/c9d0f619e01db35b52108de525b6343ed83c91f0))

## [2.17.28](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.27...v2.17.28) (2026-12-11)

### Bug Fixes

* **ci:** allow scoped sweeps with no negative cases ([ebf1e16](https://github.com/hyperi-io/hyperi-ci/commit/ebf1e16d19697296d4845f18c525c11c15b63e12))
* **ci:** fail the test stage when no language is detected ([c0bd800](https://github.com/hyperi-io/hyperi-ci/commit/c0bd800fc464601761c55a96559c7e2835dd5944))
* **ci:** pick the runner pool from repo visibility alone ([6930788](https://github.com/hyperi-io/hyperi-ci/commit/6930788d4190fa90564ac3578b48bbb19952c317))
* **ci:** retry fleet dispatches after a GitHub 5xx ([7e0d480](https://github.com/hyperi-io/hyperi-ci/commit/7e0d480f321090322439968f9296648fabcdc601))
* **ci:** skip a jobless run queued over an hour ([1623b30](https://github.com/hyperi-io/hyperi-ci/commit/1623b3084cf43b7c29183698926cff8aad64ea0a))
* **ci:** use Actions uv cache on GitHub-hosted runners only ([dab54da](https://github.com/hyperi-io/hyperi-ci/commit/dab54daf23697d786c98a0a98ee17eecfe5d11dd))
* **deps:** relock the docs tools for css-what 8.1.0 ([e02ef67](https://github.com/hyperi-io/hyperi-ci/commit/e02ef6764240d8d1938bf98a02af11f1d54c1883))
* **native-deps:** log Ubuntu archive addition at info ([061d35d](https://github.com/hyperi-io/hyperi-ci/commit/061d35d7a884bbed80300afa6b7ee8143c8eca32))
* **quality:** lint GitHub Actions workflows with actionlint ([8c18078](https://github.com/hyperi-io/hyperi-ci/commit/8c180788448255080772aa6cd7a14b7e23344901))

## [2.17.27](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.26...v2.17.27) (2026-12-10)

### Bug Fixes

* **rust:** skip runner verdicts for unsized pools ([88a0782](https://github.com/hyperi-io/hyperi-ci/commit/88a0782d1309a30a4adc2f2cfbd9fbe8360c65cc))

## [2.17.26](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.25...v2.17.26) (2026-12-10)

### Bug Fixes

* **ci:** build static libs on pinned Ubuntu 24.04 runners ([1494a46](https://github.com/hyperi-io/hyperi-ci/commit/1494a46a21c813fee1708d60176d7584ef614887))
* **ci:** keep the runner map in runners.json ([c9bb784](https://github.com/hyperi-io/hyperi-ci/commit/c9bb78469c4e06f7d1313a4d190b1a5ac891840c))
* **quality:** allow blocked-words to skip paths ([52087a1](https://github.com/hyperi-io/hyperi-ci/commit/52087a1a9f5ad1c2fbebbc8e2cb714e6aa9cea05))

## [2.17.25](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.24...v2.17.25) (2026-12-09)

### Bug Fixes

* **rust:** install a binding's test group in its test env ([e1dbbd8](https://github.com/hyperi-io/hyperi-ci/commit/e1dbbd811fd78e8f064de6b75852d69f782be5ed))

## [2.17.24](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.23...v2.17.24) (2026-12-09)

### Bug Fixes

* **ci:** let the rehearsal gate read the fixture run ([7f36ca2](https://github.com/hyperi-io/hyperi-ci/commit/7f36ca2c44292a4d9b328e7a7dd74bf1acefa6ab)), closes [#1059](https://github.com/hyperi-io/hyperi-ci/issues/1059)
* **ci:** set up Go on self-hosted runners with old Go ([b9eb7c6](https://github.com/hyperi-io/hyperi-ci/commit/b9eb7c66fe45de3c8830333b209e0b87af97681c))
* **ci:** skip the runner map for callers without a language ([31ae423](https://github.com/hyperi-io/hyperi-ci/commit/31ae423c858d2832401e2fa210ccead59c8f9c2e))
* **rust:** run binding tests on xdist workers ([73e57bc](https://github.com/hyperi-io/hyperi-ci/commit/73e57bc4b3b72aaba878af2cc942e00e520bd120))

## [2.17.23](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.22...v2.17.23) (2026-12-08)

### Bug Fixes

* **ci:** let a rehearsal clone the private hyperi-ci CLI ([66bd089](https://github.com/hyperi-io/hyperi-ci/commit/66bd089f2434a4ccb542c56ebd19b38f1482d658)), closes [#1037](https://github.com/hyperi-io/hyperi-ci/issues/1037) [#1037](https://github.com/hyperi-io/hyperi-ci/issues/1037)
* **mirror:** reject CRLF files git will store as LF ([a826b49](https://github.com/hyperi-io/hyperi-ci/commit/a826b497c0c88f5f9f6ffd542824ad658879ee32)), closes [#1055](https://github.com/hyperi-io/hyperi-ci/issues/1055)
* **push:** push to the branch's configured remote ([d887e13](https://github.com/hyperi-io/hyperi-ci/commit/d887e138fa3a07fedaae92d709463ac4c4ee017b))
* **push:** reject rebasing an amended commit onto its old copy ([e282e77](https://github.com/hyperi-io/hyperi-ci/commit/e282e772b7c8e94fe29273cfdbc13a5a947dcaf1)), closes [#230](https://github.com/hyperi-io/hyperi-ci/issues/230)
* **release:** render notes for a tag-less repo's first release ([0be036d](https://github.com/hyperi-io/hyperi-ci/commit/0be036d87ba4b4f4593e10394a54715ddc0d16ce))
* **rust:** build macOS on arm64 only ([488405a](https://github.com/hyperi-io/hyperi-ci/commit/488405a3c8a7523ca433d17b8264fd3caa8aabc5)), closes [#1040](https://github.com/hyperi-io/hyperi-ci/issues/1040)
* **rust:** skip PGO and BOLT jobs for crate-only releases ([30e819c](https://github.com/hyperi-io/hyperi-ci/commit/30e819c4aa9c7ab20e37908fc37597a67993be57)), closes [#1038](https://github.com/hyperi-io/hyperi-ci/issues/1038)
* **rust:** skip PGO and BOLT jobs without a PGO workload ([2a0120e](https://github.com/hyperi-io/hyperi-ci/commit/2a0120e78187d487d28dc380a8c3f58820be4659)), closes [#1050](https://github.com/hyperi-io/hyperi-ci/issues/1050)

## [2.17.22](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.21...v2.17.22) (2026-12-08)

### Bug Fixes

* **ci:** pick every runner from one JSON org map ([a396266](https://github.com/hyperi-io/hyperi-ci/commit/a396266fac84f8282ccebab04428ebb68291cbd7)), closes [#1036](https://github.com/hyperi-io/hyperi-ci/issues/1036) [#1036](https://github.com/hyperi-io/hyperi-ci/issues/1036)

## [2.17.21](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.20...v2.17.21) (2026-12-08)

### Bug Fixes

* **ci:** stop setup-uv caching the shared ARC uv cache ([72140bf](https://github.com/hyperi-io/hyperi-ci/commit/72140bf216d6aa83a2ef0b05e726c51826bc658b)), closes [#1042](https://github.com/hyperi-io/hyperi-ci/issues/1042)
* **rust:** run cargo package in Rust Quality ([26d9986](https://github.com/hyperi-io/hyperi-ci/commit/26d99861bf7050034641068c1b161c5e736e2458))
* **rust:** tests link the static rdkafka prefix ([22f7c32](https://github.com/hyperi-io/hyperi-ci/commit/22f7c322fe24f1db7c8dc20a3239cd84125e2ad0))

## [2.17.20](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.19...v2.17.20) (2026-12-08)

### Bug Fixes

* **quality:** run uvx tools on a GIL Python ([bcc4585](https://github.com/hyperi-io/hyperi-ci/commit/bcc4585cdf5f44ec1ccd6197d823a26700e53b88))
* **runners:** stop private repos using billed Windows and macOS runners ([bd6a985](https://github.com/hyperi-io/hyperi-ci/commit/bd6a985bb1c11fee0c52cdf5ab4c6a0fcc8c0b07)), closes [#1033](https://github.com/hyperi-io/hyperi-ci/issues/1033)
* **security:** relock the npm tools to cross-spawn 7.1.1 ([77b0859](https://github.com/hyperi-io/hyperi-ci/commit/77b08597d8f6d5641bf37718e30ec90e9b6a8b1a)), closes [#43](https://github.com/hyperi-io/hyperi-ci/issues/43) [#66](https://github.com/hyperi-io/hyperi-ci/issues/66) [#67](https://github.com/hyperi-io/hyperi-ci/issues/67)

## [2.17.19](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.18...v2.17.19) (2026-12-05)

### Bug Fixes

* **ci:** clone private submodules and siblings with the CI tools token ([c33ce06](https://github.com/hyperi-io/hyperi-ci/commit/c33ce06f8db518df7d5bc80b71fca2e08353d30f))
* **upgrade:** install updates on the running interpreter ([b4faec1](https://github.com/hyperi-io/hyperi-ci/commit/b4faec19d87037786435d3fdd9d0d3b06bb26368))

## [2.17.18](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.17...v2.17.18) (2026-12-04)

### Bug Fixes

* **ci:** let the rehearsal gate read the private fixture repos ([daaa53f](https://github.com/hyperi-io/hyperi-ci/commit/daaa53f17e7604d8e4fc220fe47c9f9af4dd2037))
* **python:** build google-re2 against the static-libs prefix ([42e6c54](https://github.com/hyperi-io/hyperi-ci/commit/42e6c542c84212baa43c193b3655b916693265ec))
* **static-libs:** build abseil and RE2 into the prefix ([ab90e48](https://github.com/hyperi-io/hyperi-ci/commit/ab90e48c05197d06222d0c9c1f3ea2a38b27b309))

## [2.17.17](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.16...v2.17.17) (2026-12-04)

### Bug Fixes

* isolate two auto-update gate tests from the environment ([9bc9945](https://github.com/hyperi-io/hyperi-ci/commit/9bc9945891a59a3a50a9f42ceea45e6263b05b0e))
* **licences:** classify the OpenSSL licence like BSD-4-Clause ([243fd26](https://github.com/hyperi-io/hyperi-ci/commit/243fd260eb551e6c05593698b08d21e46775a546))
* **quality:** exclude semgrep's secrets-inherit rule by default ([0676825](https://github.com/hyperi-io/hyperi-ci/commit/06768250979bd965a2759edfcf3b0627a1c88054))

## [2.17.16](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.15...v2.17.16) (2026-12-04)

### Bug Fixes

* log the curl TLS 1.2 fallback as info ([0196a7f](https://github.com/hyperi-io/hyperi-ci/commit/0196a7f3049c192caed5060cc446fcb7b4ef83e8))
* **quality:** show why a semgrep scan failed ([17d6566](https://github.com/hyperi-io/hyperi-ci/commit/17d65669d518fd6ed44c339d7fa31835b0f75f78))

## [2.17.15](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.14...v2.17.15) (2026-12-04)

### Bug Fixes

* **mirror:** skip images built using tags: ([df44241](https://github.com/hyperi-io/hyperi-ci/commit/df4424122505434e7e5a57ea5c05f6a7b9ecc7d4))
* **quality:** run semgrep on 3.14 and fail a crashed scan ([e0b94e5](https://github.com/hyperi-io/hyperi-ci/commit/e0b94e554ce41ddddaf3682d93d12a2fc430a602))

## [2.17.14](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.13...v2.17.14) (2026-12-04)

### Bug Fixes

* **ci:** build x64 static libs on ARC if the repo is private ([6fd7d6f](https://github.com/hyperi-io/hyperi-ci/commit/6fd7d6f41344adda36dd1c753fcb759c51fd1268))
* **ci:** let hyperi-ci's tests run when alint can't install ([6a16294](https://github.com/hyperi-io/hyperi-ci/commit/6a1629438416ffdd47309bc727094ed2abf10bb6))
* **ci:** let tests read private sibling repos with an org token ([1de8846](https://github.com/hyperi-io/hyperi-ci/commit/1de88467b51445589d9e621757ff660b683e6ae1))
* **ci:** let the mirror token find hyperi-ci's default branch ([232967a](https://github.com/hyperi-io/hyperi-ci/commit/232967ab3cdd72dfd5c1b04655232e07715c8131))
* fall back to TLS 1.2 where curl can't require 1.3 ([2b46182](https://github.com/hyperi-io/hyperi-ci/commit/2b46182828813bd8613fedf82abba8acb693015b))
* fetch mirrored files from private repos through gh api ([5fc2345](https://github.com/hyperi-io/hyperi-ci/commit/5fc2345e24c0d99787a4da0efd4051805e0178ec))
* **licenses:** point Cargo workspace members at the workspace licence ([6fbf9a1](https://github.com/hyperi-io/hyperi-ci/commit/6fbf9a18ba17cc2499f5471fca85ee45a5ead9e3))
* make public callers private with hyperi-ci and restore them ([6fecff9](https://github.com/hyperi-io/hyperi-ci/commit/6fecff9d31bbbee267df4395f0b4c5340686df86))
* **python:** install the headers google-re2 builds against ([182366f](https://github.com/hyperi-io/hyperi-ci/commit/182366f15f16cd77779a09f2685b8a3d1a79f800))
* **python:** make 3.15 the fleet default ([32365eb](https://github.com/hyperi-io/hyperi-ci/commit/32365ebb7f453aabde9d9d189bbe6b56be4fefe5))
* **python:** unset GITHUB_ACTIONS for uv sync source builds ([c87fe35](https://github.com/hyperi-io/hyperi-ci/commit/c87fe3598fc1d86965e6870a74aa81f0f2aafe2a))
* **quality:** install alint from its PyPI wheel ([93ac4a7](https://github.com/hyperi-io/hyperi-ci/commit/93ac4a735c590855b596734a0be08133296b403f))
* **quality:** point the alint install hint at PyPI and alint.org ([3ff10f7](https://github.com/hyperi-io/hyperi-ci/commit/3ff10f70ac7b08177414264184b7164719e614b5))
* **release:** add sign dist for release files ([e54fe5b](https://github.com/hyperi-io/hyperi-ci/commit/e54fe5b377430c891e8a3449169c66e72d2dce73))
* **rust:** add a separate runner setting for Rust Quality ([20b03f8](https://github.com/hyperi-io/hyperi-ci/commit/20b03f8d5aa45ea4c5ebb117f90385e71e519da8))
* **rust:** add a separate runner variable for Test ([c9df7ac](https://github.com/hyperi-io/hyperi-ci/commit/c9df7ac207f2a50057c456eb16c42cb98cecc70e))
* **rust:** test Python bindings on each listed Python ([b95e725](https://github.com/hyperi-io/hyperi-ci/commit/b95e725dd96422c8487ca7c9a215b8401d6b566b))
* **security:** add keyless Sigstore signing for images and sums ([513a36b](https://github.com/hyperi-io/hyperi-ci/commit/513a36b8845b7a7ae25c8ca46c123c1713f8d291))
* **security:** publish a SHA-512 sum beside each SHA-256 one ([1f6186f](https://github.com/hyperi-io/hyperi-ci/commit/1f6186ff6eb73154f0971b15fc4015492c4820de))
* **security:** relock the node tools to clear the dompurify alerts ([aaee976](https://github.com/hyperi-io/hyperi-ci/commit/aaee976ed195ccf1038f4a0393570b56ef3e7ded))

## [2.17.13](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.12...v2.17.13) (2026-12-03)

### Bug Fixes

* **release:** let released private products publish ([351ab6e](https://github.com/hyperi-io/hyperi-ci/commit/351ab6ecd48c896cd6743b6a1c4a72858a4bb4fc))
* **rust:** download static libs from downloads.hyperi.io ([a7aaf7b](https://github.com/hyperi-io/hyperi-ci/commit/a7aaf7bd0e4d324950a9cda5dfa24a7e93fafa5d))
* **security:** sign APK indexes with SHA-256 ([59158d4](https://github.com/hyperi-io/hyperi-ci/commit/59158d4dca9778ec282edb43231ad4d1f4ba021f))
* **security:** sign every Linux repo with SHA-512 ([46c4704](https://github.com/hyperi-io/hyperi-ci/commit/46c4704b8e7b6285bc887510542a257ee345ef78))
* **security:** use TLS 1.3 for downloads with host exceptions ([0ae93a6](https://github.com/hyperi-io/hyperi-ci/commit/0ae93a6421bf17618821317aba98a341f0e66915))

## [2.17.12](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.11...v2.17.12) (2026-12-02)

### Bug Fixes

* **rust:** keep the test stage on all features by default ([fd318d9](https://github.com/hyperi-io/hyperi-ci/commit/fd318d996e6b8e37522c8d699e70de7e327a7089))

## [2.17.11](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.10...v2.17.11) (2026-12-02)

### Bug Fixes

* **quality:** fail on customer names in files, commits and PR text ([1a6e4bb](https://github.com/hyperi-io/hyperi-ci/commit/1a6e4bb17ffcff8aed099b85451ffb9681894c6a))

## [2.17.10](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.9...v2.17.10) (2026-12-02)

### Bug Fixes

* **rust:** let quality and test share one features key ([49913f5](https://github.com/hyperi-io/hyperi-ci/commit/49913f525ea0652e30a6f2134be7c5846dcb7d30))

## [2.17.9](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.8...v2.17.9) (2026-11-30)

### Bug Fixes

* **rust:** stop the floor-off warning claiming the binary needs v3 ([2c3ef02](https://github.com/hyperi-io/hyperi-ci/commit/2c3ef0208873f7fe9fb8fc90849ad716a68fc638))

## [2.17.8](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.7...v2.17.8) (2026-11-29)

### Bug Fixes

* **rust:** build x86_64 Linux at the CPU floor by default ([fe3f382](https://github.com/hyperi-io/hyperi-ci/commit/fe3f382d46773af41a4ca5e02a7d80ab2f73de49))

## [2.17.7](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.6...v2.17.7) (2026-11-29)

### Bug Fixes

* **rust:** check the CPU floor on a copy without the ISA note ([b94f72a](https://github.com/hyperi-io/hyperi-ci/commit/b94f72a83a4c9c2b2c801fbd03e49b1bf0531dcf))

## [2.17.6](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.5...v2.17.6) (2026-11-29)

### Bug Fixes

* **rust:** budget 6 GiB a job for free-runner coverage builds ([93e339d](https://github.com/hyperi-io/hyperi-ci/commit/93e339dbcd222abc88a9e19c4744f32790f44a30))

## [2.17.5](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.4...v2.17.5) (2026-11-29)

### Bug Fixes

* **rust:** run the CPU floor check on a baseline libc ([f3930e7](https://github.com/hyperi-io/hyperi-ci/commit/f3930e74dce1331a78830a698b9da2286a1ff977))
* **rust:** use a notice for skipped prerelease optimisation ([8993f7f](https://github.com/hyperi-io/hyperi-ci/commit/8993f7f93e6dec43670365396c2498e040209728))

## [2.17.4](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.3...v2.17.4) (2026-11-28)

### Bug Fixes

* **rust:** check CPU floor binaries under qemu ([cf39295](https://github.com/hyperi-io/hyperi-ci/commit/cf39295af41f96ca7cd7f5c9809e318c3bf08b90))

## [2.17.3](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.2...v2.17.3) (2026-11-28)

### Bug Fixes

* **rust:** add an opt-in x86-64-v3 CPU floor ([7a6a459](https://github.com/hyperi-io/hyperi-ci/commit/7a6a459f30499ab2f03d2be5136a6b7c7ea455a8))

## [2.17.2](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.1...v2.17.2) (2026-11-27)

### Bug Fixes

* **native-deps:** skip retries for sources we don't use ([be2246c](https://github.com/hyperi-io/hyperi-ci/commit/be2246c79d7d890abbe81eafa0d033dba6c29732))

## [2.17.1](https://github.com/hyperi-io/hyperi-ci/compare/v2.17.0...v2.17.1) (2026-11-27)

### Bug Fixes

* **diagram-check:** run merrow diagram lint ([8272351](https://github.com/hyperi-io/hyperi-ci/commit/8272351a0a519af45e62f5408c326ea81570a2dc)), closes [#912](https://github.com/hyperi-io/hyperi-ci/issues/912)
* **rust:** run bench-memory and pass the profile to generate-artefacts ([2d504ae](https://github.com/hyperi-io/hyperi-ci/commit/2d504ae3ef7c42daabeb3310a5130a9cd207ab99)), closes [#971](https://github.com/hyperi-io/hyperi-ci/issues/971)

## [2.17.0](https://github.com/hyperi-io/hyperi-ci/compare/v2.16.7...v2.17.0) (2026-11-26)

### Features

* **rust:** test, build and publish maturin Python bindings ([414a018](https://github.com/hyperi-io/hyperi-ci/commit/414a01858714a9aa37166c0fc337ae7711093545))

## [2.16.7](https://github.com/hyperi-io/hyperi-ci/compare/v2.16.6...v2.16.7) (2026-11-26)

### Bug Fixes

* **rust:** add a blocking mode to the rustdoc check ([6861ed3](https://github.com/hyperi-io/hyperi-ci/commit/6861ed33c080eb244e139368e35cd1c26888e143))

## [2.16.6](https://github.com/hyperi-io/hyperi-ci/compare/v2.16.5...v2.16.6) (2026-11-26)

### Bug Fixes

* **memwatch:** stop a stalled test only when memory is short ([55dae84](https://github.com/hyperi-io/hyperi-ci/commit/55dae84462e6dba593a8c548f07116af47390e21))

## [2.16.5](https://github.com/hyperi-io/hyperi-ci/compare/v2.16.4...v2.16.5) (2026-11-26)

### Bug Fixes

* **semver-checks:** accept a reviewed break for one release ([34daafe](https://github.com/hyperi-io/hyperi-ci/commit/34daafe83577157dfc2d6090d6b32a10d051ff6c))

## [2.16.4](https://github.com/hyperi-io/hyperi-ci/compare/v2.16.3...v2.16.4) (2026-11-26)

### Bug Fixes

* **rust:** publish every crate in a multi-crate workspace ([35348f8](https://github.com/hyperi-io/hyperi-ci/commit/35348f82abe71bafd1cc2a94721f3acc18087e70))

## [2.16.3](https://github.com/hyperi-io/hyperi-ci/compare/v2.16.2...v2.16.3) (2026-11-25)

### Bug Fixes

* **mirror:** skip compose images a service builds ([9ce7daf](https://github.com/hyperi-io/hyperi-ci/commit/9ce7dafd03b44d818fdee0831b7cb4d23e8c49ae))

## [2.16.2](https://github.com/hyperi-io/hyperi-ci/compare/v2.16.1...v2.16.2) (2026-11-25)

### Bug Fixes

* **rust:** add per-OS features and clippy-only mode ([9b486dd](https://github.com/hyperi-io/hyperi-ci/commit/9b486dd4de42eda7daa03015e3c293a9e28811b1))

## [2.16.1](https://github.com/hyperi-io/hyperi-ci/compare/v2.16.0...v2.16.1) (2026-11-24)

### Bug Fixes

* **gate:** name the PR run when Gate skips a branch push ([529107c](https://github.com/hyperi-io/hyperi-ci/commit/529107cf3f80ec682fd27b387aeea5d60e75cb92)), closes [scalo-rs#558](https://github.com/hyperi-io/scalo-rs/issues/558)
* **linux-repo:** add linux-repo.yml to publish package repos ([2498443](https://github.com/hyperi-io/hyperi-ci/commit/24984439db4f2ee5be2a6519db242b345f91a0ca))
* **native-deps:** install protoc's include tree from the pinned zip ([b25f3d8](https://github.com/hyperi-io/hyperi-ci/commit/b25f3d8c055edddcfbd45ea3d7e41ed2c0f6a96c))
* **rust:** limit hosted macOS and Windows tests on private repos ([9bfc883](https://github.com/hyperi-io/hyperi-ci/commit/9bfc883895a89b417c7eb41742a5aa58a6da9175))
* **security:** keep the release bot key out of Plan and Quality ([d9a2018](https://github.com/hyperi-io/hyperi-ci/commit/d9a2018b0c9129d6c45a988859b375f348abb22f))
* **security:** sign a release's SHA256SUMS in linux-repo ([739d2da](https://github.com/hyperi-io/hyperi-ci/commit/739d2dad1785615c34cc35ff99ed6ff03d8a95e2))

## [2.16.0](https://github.com/hyperi-io/hyperi-ci/compare/v2.15.10...v2.16.0) (2026-11-24)

### Features

* **linux-repo:** publish signed apt, dnf and apk repositories on R2 ([efbe54b](https://github.com/hyperi-io/hyperi-ci/commit/efbe54bc84b2f0c7e5d2211e8ea975e8bab3bb4b))

## [2.15.10](https://github.com/hyperi-io/hyperi-ci/compare/v2.15.9...v2.15.10) (2026-11-23)

### Bug Fixes

* **alint:** log paths, skip fixture newline checks ([a4122cc](https://github.com/hyperi-io/hyperi-ci/commit/a4122cce509e3dfe1c37b8e8f7480ca249bde720))
* **types:** annotate context managers as Generator ([cdb4f3a](https://github.com/hyperi-io/hyperi-ci/commit/cdb4f3a5f7cc808731c27d42748f7e62861f7843))

## [2.15.9](https://github.com/hyperi-io/hyperi-ci/compare/v2.15.8...v2.15.9) (2026-11-23)

### Bug Fixes

* **memory:** account for memory.high in the cgroup budget ([de67256](https://github.com/hyperi-io/hyperi-ci/commit/de67256f708cb955a9756b7905ed791c3c3bc29b))

## [2.15.8](https://github.com/hyperi-io/hyperi-ci/compare/v2.15.7...v2.15.8) (2026-11-23)

### Bug Fixes

* **release:** skip partial version stamps ([c6ce4fd](https://github.com/hyperi-io/hyperi-ci/commit/c6ce4fdc4a91351d08d72e331df3888a94a94782))

## [2.15.7](https://github.com/hyperi-io/hyperi-ci/compare/v2.15.6...v2.15.7) (2026-11-23)

### Bug Fixes

* **test:** stop a Rust test run that thrashes swap ([3703e91](https://github.com/hyperi-io/hyperi-ci/commit/3703e91c1e0ed879b4e82b0d5376339978bf6b9c))

## [2.15.6](https://github.com/hyperi-io/hyperi-ci/compare/v2.15.5...v2.15.6) (2026-11-23)

### Bug Fixes

* **push:** reject a pull that would undo a local rebase ([d4d98dc](https://github.com/hyperi-io/hyperi-ci/commit/d4d98dca89640866c4a7c91e04af524178bd06b8))

## [2.15.5](https://github.com/hyperi-io/hyperi-ci/compare/v2.15.4...v2.15.5) (2026-11-23)

### Bug Fixes

* **charts:** retry chart pushes when GHCR can't find the manifest ([7ddbdb0](https://github.com/hyperi-io/hyperi-ci/commit/7ddbdb079a1f6807a1573e6db7a29de2f20f3fe5))
* **native-deps:** install protoc from its release as a fallback ([5ca8ae5](https://github.com/hyperi-io/hyperi-ci/commit/5ca8ae5843472c9463f9a948b259916cbc1e66bc))
* **native-deps:** retry brew and choco installs ([5b1a9b5](https://github.com/hyperi-io/hyperi-ci/commit/5b1a9b5ee3da20733743d52e01cda463be7228c4))
* **pgo:** fail the profile phase when the workload wrote no profile ([e04414f](https://github.com/hyperi-io/hyperi-ci/commit/e04414fb5759b9341c57d46146b0ad5c966bd1f4))

## [2.15.4](https://github.com/hyperi-io/hyperi-ci/compare/v2.15.3...v2.15.4) (2026-11-23)

### Bug Fixes

* **dispatch:** separate signal exits from missing handlers ([d7c2dea](https://github.com/hyperi-io/hyperi-ci/commit/d7c2dea7facc83c77a6a71b81c5d28d35d79143c))

## [2.15.3](https://github.com/hyperi-io/hyperi-ci/compare/v2.15.2...v2.15.3) (2026-11-21)

### Bug Fixes

* **check:** skip the host lock for checks with a grant ([6026eac](https://github.com/hyperi-io/hyperi-ci/commit/6026eac110dbc31352ff0ac5ed44277e5f8f23b8))
* **ci:** export will-release and next-version to callers ([8d904aa](https://github.com/hyperi-io/hyperi-ci/commit/8d904aa8d783bb73e36adce879ded9dd5c4805fb))
* **ci:** pass runner-default to the release tail ([2210e9c](https://github.com/hyperi-io/hyperi-ci/commit/2210e9cc1d083bb6fadcbdb2ab6892e0a629b541))
* **go-ci:** run the beta notice from the workspace ([8ed6fa1](https://github.com/hyperi-io/hyperi-ci/commit/8ed6fa131bd84f9cabc86889c8e214f3dbf0eded))
* **release-tail:** add a runner-default input ([f4ecdbc](https://github.com/hyperi-io/hyperi-ci/commit/f4ecdbc3c01f787322a5e8ee40ebf12c6864ac06))

## [2.15.2](https://github.com/hyperi-io/hyperi-ci/compare/v2.15.1...v2.15.2) (2026-11-21)

### Bug Fixes

* **fleet:** run four fixtures from hyperi-ci-test ([805b81e](https://github.com/hyperi-io/hyperi-ci/commit/805b81e6022147f66af1e73ac808a1b080d58317))
* **fleet:** run the python-lib fixture from hyperi-ci-test ([716e1b6](https://github.com/hyperi-io/hyperi-ci/commit/716e1b65b6a9908ce4f7ab2e75b54adc1b5ef70f))
* **native-deps:** install protoc on macOS and Windows ([b119418](https://github.com/hyperi-io/hyperi-ci/commit/b119418c0f95daaa20fb57030592980ef9c546a8))

## [2.15.1](https://github.com/hyperi-io/hyperi-ci/compare/v2.15.0...v2.15.1) (2026-11-20)

### Bug Fixes

* **ci:** run Go, TypeScript and IaC from a project dir ([3ff543e](https://github.com/hyperi-io/hyperi-ci/commit/3ff543eacbc566d2a6283f267d75df5be2c40afb))
* **ci:** run Python pipeline from a project dir ([6d41708](https://github.com/hyperi-io/hyperi-ci/commit/6d417084fe03314970133ff36ea1649c3f4e5148))
* **ci:** run Rust pipeline from a project dir ([546a87d](https://github.com/hyperi-io/hyperi-ci/commit/546a87d387600ee42c9121d10c4d1a8094ce8b95))
* **fleet:** run fixtures that share a repo ([7f5f97f](https://github.com/hyperi-io/hyperi-ci/commit/7f5f97f0362ec8a12461f8a2ff393a6db3098fd1))
* **fleet:** run Rust fixtures from hyperi-ci-test ([1afddeb](https://github.com/hyperi-io/hyperi-ci/commit/1afddebfe8f45940c5620eea8b668e3b79931940))
* **quality:** apply the 7-day cooldown to uvx tool dependencies ([a0f1b51](https://github.com/hyperi-io/hyperi-ci/commit/a0f1b51eb153c71bcb741550d1997d10fcdf3cc3))
* **rust-ci:** use project-dir in concurrency group ([362722b](https://github.com/hyperi-io/hyperi-ci/commit/362722b2a6506dfa5cbec9e4ce971fb0454934ac))

## [2.15.0](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.82...v2.15.0) (2026-11-20)

### Features

* **rust:** build, test and release Windows and macOS targets ([2ccd6d0](https://github.com/hyperi-io/hyperi-ci/commit/2ccd6d0fb6e139549ad10e4baaa5959341dd04d2))

### Bug Fixes

* **predict-version:** add Windows and macOS legs from build.rust.targets ([7ab3422](https://github.com/hyperi-io/hyperi-ci/commit/7ab3422885799ec4f10eb600fe0dbe89ce7689eb))
* **push:** run Rust pre-push checks on the offload host ([f98cdd6](https://github.com/hyperi-io/hyperi-ci/commit/f98cdd6c3288c6bcd02be6ebe4f9ef92c0fde652)), closes [#913](https://github.com/hyperi-io/hyperi-ci/issues/913)
* **setup-nextest:** install the x64 build on Windows runners ([0d41e8d](https://github.com/hyperi-io/hyperi-ci/commit/0d41e8d920492698d51a790ce11567d6b057e2ac))

## [2.14.82](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.81...v2.14.82) (2026-11-19)

### Bug Fixes

* **rust:** show that the memory peak counts page cache ([ad5a5ee](https://github.com/hyperi-io/hyperi-ci/commit/ad5a5ee07963d115391adbd5e437fb8c20d2372e))

## [2.14.81](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.80...v2.14.81) (2026-11-18)

### Bug Fixes

* **native-deps:** add missing Ubuntu APT sources ([4f8822e](https://github.com/hyperi-io/hyperi-ci/commit/4f8822e2eb686a8250ef7f86a88c9f07b000e466))
* **push:** resolve a relative -C path before the gates run ([d123f75](https://github.com/hyperi-io/hyperi-ci/commit/d123f75a5731b2a7cf8e75c8956fdd96ced052c1))

## [2.14.80](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.79...v2.14.80) (2026-11-17)

### Bug Fixes

* **native-deps:** install headless Chrome's libraries for playwright ([87b3145](https://github.com/hyperi-io/hyperi-ci/commit/87b3145a5662bb6b6b651a657475b850057196d8))

## [2.14.79](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.78...v2.14.79) (2026-11-17)

### Bug Fixes

* **licenses:** complete general-oss migration ([dedc2ad](https://github.com/hyperi-io/hyperi-ci/commit/dedc2ad6e816f13d120b2e9fcfade7fc697f7983))
* **quality:** fetch the diagram checker from hyperi-ai main ([d5de0bc](https://github.com/hyperi-io/hyperi-ci/commit/d5de0bc4f66c8cbcc91977549a4c1839b45f4cae))

## [2.14.78](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.77...v2.14.78) (2026-11-17)

### Bug Fixes

* **quality:** update diagram checker pin ([7a92db8](https://github.com/hyperi-io/hyperi-ci/commit/7a92db885108fc9d4cceacfd9794ab3f4c69ae44))

## [2.14.77](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.76...v2.14.77) (2026-11-17)

### Bug Fixes

* **native-deps:** install headless Chrome's libraries for puppeteer ([75a4f24](https://github.com/hyperi-io/hyperi-ci/commit/75a4f2496019861eca10aa06635cedcacebc123e))

## [2.14.76](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.75...v2.14.76) (2026-11-17)

### Bug Fixes

* **init:** resolve repo licences from classification ([02fc592](https://github.com/hyperi-io/hyperi-ci/commit/02fc592a61facbe5f962edf3dfd320fc485da67e))

## [2.14.75](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.74...v2.14.75) (2026-11-17)

### Bug Fixes

* **quality:** run markdownlint from the directory holding its config ([d81f16b](https://github.com/hyperi-io/hyperi-ci/commit/d81f16ba07986c6f6cb490fc897427e13b1c5001))

## [2.14.74](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.73...v2.14.74) (2026-11-17)

### Bug Fixes

* **quality:** parse sequence diagrams that use box groups ([0d957d0](https://github.com/hyperi-io/hyperi-ci/commit/0d957d04f175b5d46a173bede7f5a4a63899cc79))

## [2.14.73](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.72...v2.14.73) (2026-11-17)

### Bug Fixes

* **quality:** make lint-docs on a subdirectory read the repo ([04d2d71](https://github.com/hyperi-io/hyperi-ci/commit/04d2d71ee61d4e4623f1234c54e00927b56144ff))
* **upgrade:** log the version actually installed ([3221dc9](https://github.com/hyperi-io/hyperi-ci/commit/3221dc97abc4c21b8f7f4ed102629351e95ac4cc))

## [2.14.72](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.71...v2.14.72) (2026-11-17)

### Bug Fixes

* **ci:** fetch the diagram checker before quality runs ([d1f9f98](https://github.com/hyperi-io/hyperi-ci/commit/d1f9f98ecc963466902db38e5c420ed4880fe3e7))
* **ci:** never run a fork pull request on self-hosted runners ([5be0d25](https://github.com/hyperi-io/hyperi-ci/commit/5be0d250d5d3efa53b6ada5258dd83d9d6cbdd98))
* **quality:** let quality.ignore leave a page out of diagram-check ([3d8c69d](https://github.com/hyperi-io/hyperi-ci/commit/3d8c69de5ed9c143b4935af68ac2d853319e8057))

## [2.14.71](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.70...v2.14.71) (2026-11-16)

### Bug Fixes

* **ci:** mirror a repo's Docker Hub pins before its tests run ([#889](https://github.com/hyperi-io/hyperi-ci/issues/889)) ([2a13520](https://github.com/hyperi-io/hyperi-ci/commit/2a13520fbfa7aad200d05787e7634aebeb65d9a3))
* **ci:** run this repo's maintenance jobs on free runners ([2e8cc4a](https://github.com/hyperi-io/hyperi-ci/commit/2e8cc4aafadb5584ef89166168b665b441505f06))
* **quality:** check mermaid diagrams against the HyperI diagram standard ([fb4b5f0](https://github.com/hyperi-io/hyperi-ci/commit/fb4b5f0b7d00264730557aff321ac5c945ce62c4))
* **quality:** honour the root markdownlint-cli2 ignores ([e095c30](https://github.com/hyperi-io/hyperi-ci/commit/e095c30f5095b19be4c20e96788a9f63f54b92ea))
* **quality:** skip releaserc warnings for repo-run releases ([6b48194](https://github.com/hyperi-io/hyperi-ci/commit/6b48194e3ead23bbf8aee33b6c400910e8377479))

## [2.14.70](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.69...v2.14.70) (2026-11-16)

### Bug Fixes

* **ci:** copy the fleet's Docker Hub images to a GHCR mirror ([e5f0649](https://github.com/hyperi-io/hyperi-ci/commit/e5f06494d63e029fe07946adef621dd278f13e0d)), closes [#523](https://github.com/hyperi-io/hyperi-ci/issues/523)
* **ci:** cut release-flow comments to their constraints ([ce07daa](https://github.com/hyperi-io/hyperi-ci/commit/ce07daa47bc054a3df969ece6ac8dd53392ee9b7))
* **ci:** drop the dead dispatch trigger from the language workflows ([4796d72](https://github.com/hyperi-io/hyperi-ci/commit/4796d72d9d32afebb407960bf1219ee0fbc06501))
* **ci:** hold the CLI's third-party deps to the 7-day cooldown ([42d07fa](https://github.com/hyperi-io/hyperi-ci/commit/42d07faa1e76230cf2a1065424fb5962b4795193))
* **ci:** install predict-version's uv through the setup-uv composite ([aefefb8](https://github.com/hyperi-io/hyperi-ci/commit/aefefb80da7ef2932422b51b52f1cb7059acab86))
* **ci:** install semantic-release from a committed lock ([92288de](https://github.com/hyperi-io/hyperi-ci/commit/92288de783ae090fd00411f73a05bf60c1916c40))
* **ci:** install uv through one retrying composite ([a3e72b5](https://github.com/hyperi-io/hyperi-ci/commit/a3e72b546dfb5e8417c66d39549b5fc53c862c84))
* **ci:** read the public fixtures with the job token ([ceaa773](https://github.com/hyperi-io/hyperi-ci/commit/ceaa77303dfdd131ea2abb792793e6c237ec9b37))
* **ci:** resolve the locked semantic-release plugins under npx ([f208cc7](https://github.com/hyperi-io/hyperi-ci/commit/f208cc70e06205f9df6c265a0313d8ef0bed1656))
* **tests:** share git helpers and fold repeated tests ([83eb1ff](https://github.com/hyperi-io/hyperi-ci/commit/83eb1ff328c19bbe8ff6ad6bb47a8e7d621bb12e))

## [2.14.69](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.68...v2.14.69) (2026-11-15)

### Bug Fixes

* **container:** copy THIRD-PARTY-NOTICES into the image ([f89ec32](https://github.com/hyperi-io/hyperi-ci/commit/f89ec326957ac0f8f3f36ee3bbe888022c5cb4df))
* **security:** redact gitleaks output and pin every apt key ([59c0df9](https://github.com/hyperi-io/hyperi-ci/commit/59c0df998c908112eb371d33be5f4868be3b216e))

## [2.14.68](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.67...v2.14.68) (2026-11-15)

### Bug Fixes

* **core:** cut dead code and duplicate helpers ([6dce355](https://github.com/hyperi-io/hyperi-ci/commit/6dce3559effc5803c17dd9c79206d2e5950dd263))

## [2.14.67](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.66...v2.14.67) (2026-11-14)

### Bug Fixes

* **commits:** stop checking register words in CI ([61f5524](https://github.com/hyperi-io/hyperi-ci/commit/61f5524bcf84f9a7736aba0acf50aa4d10470937))

## [2.14.66](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.65...v2.14.66) (2026-11-14)

### Bug Fixes

* **commits:** warn on vendor wording ([dea4454](https://github.com/hyperi-io/hyperi-ci/commit/dea4454a9da123bc21f1ca754498d0f495550f2f))

## [2.14.65](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.64...v2.14.65) (2026-11-14)

### Bug Fixes

* **quality:** log the pinned version each gate tool runs ([dadf1f1](https://github.com/hyperi-io/hyperi-ci/commit/dadf1f1b6d1dfd73be32aad3956ec16f95b5c603))

## [2.14.64](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.63...v2.14.64) (2026-11-14)

### Bug Fixes

* **deps:** bump drifted pins (versions-audit) ([#711](https://github.com/hyperi-io/hyperi-ci/issues/711)) ([fc7c49c](https://github.com/hyperi-io/hyperi-ci/commit/fc7c49c057ee60165dbae1ed716adaffe77d78f1))
* **release:** give semantic-release one token variable ([636eba9](https://github.com/hyperi-io/hyperi-ci/commit/636eba91e27537cef0d3aa3c882790abbfa45648)), closes [#738](https://github.com/hyperi-io/hyperi-ci/issues/738)

## [2.14.63](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.62...v2.14.63) (2026-11-13)

### Bug Fixes

* **licences:** add BlueOak-1.0.0 to the ok list ([9876d54](https://github.com/hyperi-io/hyperi-ci/commit/9876d546c8fefa09eb1c9e39b287fab7c0b6056a))
* **release:** skip candidate commit-back, sync promotes, fix R2 URL ([0510814](https://github.com/hyperi-io/hyperi-ci/commit/05108147359326abf0e58f95b6a8c3a38f3d4699))

## [2.14.62](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.61...v2.14.62) (2026-11-13)

### Bug Fixes

* **charts:** fail in Quality when Helm has nothing to publish ([623e649](https://github.com/hyperi-io/hyperi-ci/commit/623e649f3a2705f901dfe53ab9e971ac1fef1f1d))
* **commits:** warn on register words in subjects and titles ([6cb0fd2](https://github.com/hyperi-io/hyperi-ci/commit/6cb0fd2860136f139384a40d6558363398eb20f5))

## [2.14.61](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.60...v2.14.61) (2026-11-13)

### Bug Fixes

* **licences:** match npm workspace keys the checker uses ([34e2280](https://github.com/hyperi-io/hyperi-ci/commit/34e2280316b1677871e0e88cee30f7533ca05036))
* **licences:** ship notices in dist for a Python image ([3620985](https://github.com/hyperi-io/hyperi-ci/commit/3620985ce4a4633bd69da5e25f2090bdff160839))

## [2.14.60](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.59...v2.14.60) (2026-11-12)

### Bug Fixes

* **ci:** build arm64 on the Ubuntu 26.04 runner ([23b30cd](https://github.com/hyperi-io/hyperi-ci/commit/23b30cd061ba94c39810b287daab330f598e3151))
* **licences:** check npm workspace packages ([c5c87a5](https://github.com/hyperi-io/hyperi-ci/commit/c5c87a5ec266b71e8c71656160f65e3bc56c7018)), closes [#854](https://github.com/hyperi-io/hyperi-ci/issues/854) [#850](https://github.com/hyperi-io/hyperi-ci/issues/850)
* **licences:** cut the gate back to one table ([e9b6a0c](https://github.com/hyperi-io/hyperi-ci/commit/e9b6a0c07d6bf7177336c7f227bef63e3d2bc256))
* **native-deps:** install the PostgreSQL and MariaDB ODBC drivers ([b19ab68](https://github.com/hyperi-io/hyperi-ci/commit/b19ab68f6796643500a1b59c0d83b0b2de6f8078)), closes [#274](https://github.com/hyperi-io/hyperi-ci/issues/274) [#803](https://github.com/hyperi-io/hyperi-ci/issues/803)
* **push:** keep a merge from main when pulling ([e4394af](https://github.com/hyperi-io/hyperi-ci/commit/e4394af5f4fe339839feb2adfaf155d9b852ff55))

## [2.14.59](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.58...v2.14.59) (2026-11-12)

### Bug Fixes

* **licences:** prefer an SPDX License field over classifiers ([3bf2add](https://github.com/hyperi-io/hyperi-ci/commit/3bf2add5e335aa50e586783907bf2ff5344947f8))
* **licences:** read ISC text and print the policy verdict ([0cb1afc](https://github.com/hyperi-io/hyperi-ci/commit/0cb1afc5962694a772770e4dea12d1bed322d78b))
* **release:** release candidates and promote ([d775c09](https://github.com/hyperi-io/hyperi-ci/commit/d775c09a3a90dee32ec5832b3cd806d822058f97))
* **release:** report a hotfix that skipped its candidate ([694e34f](https://github.com/hyperi-io/hyperi-ci/commit/694e34f69bed448a2638a8e862414257861e8b17))

## [2.14.58](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.57...v2.14.58) (2026-11-10)

### Bug Fixes

* **ci:** declare the release tail's candidate input ([eadd9a1](https://github.com/hyperi-io/hyperi-ci/commit/eadd9a1dadffbe0f6dfca80bb7716116a694c03f))
* **ci:** split Rust GA builds into three jobs ([3c82ff3](https://github.com/hyperi-io/hyperi-ci/commit/3c82ff3d81d902b0aae6d95bbc5bc9ccc856c78e))
* **rust:** emit the contract only from the phase that packaged ([010011a](https://github.com/hyperi-io/hyperi-ci/commit/010011a65fe884a71936222f4f358b7b85ac33fa))

## [2.14.57](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.56...v2.14.57) (2026-11-10)

### Bug Fixes

* **ci:** report a bare workflow_dispatch as a notice ([7b33e05](https://github.com/hyperi-io/hyperi-ci/commit/7b33e0593ec0d6cc0cf12c1738463c28ddbfd949)), closes [#alerts-build](https://github.com/hyperi-io/hyperi-ci/issues/alerts-build)
* **rust:** mark the build done when the optimise phase finishes it ([f4ed682](https://github.com/hyperi-io/hyperi-ci/commit/f4ed68288867defbe116fe5f0d25da3d2a77c93b))
* **rust:** run a PGO + BOLT build one phase per job ([7b23148](https://github.com/hyperi-io/hyperi-ci/commit/7b23148b3d1b9d9924900682dcaaafeb77c8f354))

## [2.14.56](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.55...v2.14.56) (2026-11-09)

### Bug Fixes

* **ci:** route runners by repo visibility, one mode per run ([dbc12ad](https://github.com/hyperi-io/hyperi-ci/commit/dbc12adaa804cbb06b451e2b383fc321bf92f923))
* **licences:** judge a bare BSD from upstream text ([ecb13d5](https://github.com/hyperi-io/hyperi-ci/commit/ecb13d55030c4980b1d6d876290dc7dc6b05b048))

## [2.14.55](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.54...v2.14.55) (2026-11-09)

### Bug Fixes

* **check:** run a local check in a memory-capped scope ([7260d53](https://github.com/hyperi-io/hyperi-ci/commit/7260d539da3784200c050c0d3688bf361cc2e7ac))
* **rust:** log memory stall time and OOM kills per phase ([e0a6e3d](https://github.com/hyperi-io/hyperi-ci/commit/e0a6e3d79588b6eec9bd0cdddf043000a6263937))

## [2.14.54](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.53...v2.14.54) (2026-11-09)

### Bug Fixes

* **rust:** log test-compile and test-run memory peaks, and swap peak ([25efe0d](https://github.com/hyperi-io/hyperi-ci/commit/25efe0d6e79e4968119c4292b0821e99bf5ebd05))

## [2.14.53](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.52...v2.14.53) (2026-11-09)

### Bug Fixes

* **licences:** allow CDLA-Permissive-2.0 with the permissive group ([4946549](https://github.com/hyperi-io/hyperi-ci/commit/494654928990808b1a23bdb3e519b89574cc14f4))
* **rust:** plan 4 GiB per cargo job on free runners ([c0cf920](https://github.com/hyperi-io/hyperi-ci/commit/c0cf9203c4a99b3a7664034aeb47c463535be1ef))

## [2.14.52](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.51...v2.14.52) (2026-11-09)

### Bug Fixes

* **ci:** add swap on free runners before cargo runs ([1e5ef9b](https://github.com/hyperi-io/hyperi-ci/commit/1e5ef9bf8561ec1e75b15a2595a8839b9cb3b470))
* **ci:** fetch a pinned GitHub release asset through the API on failure ([ce0ac36](https://github.com/hyperi-io/hyperi-ci/commit/ce0ac364e42154f9634aa4bb0caaf2862ef87678))
* **quality:** check only crates the build's targets link ([6b18532](https://github.com/hyperi-io/hyperi-ci/commit/6b18532832e14c092d2c5f44b825f5065e566046))
* **quality:** read missing licence text from the package's repository ([f925a20](https://github.com/hyperi-io/hyperi-ci/commit/f925a20f706a9f11e89a37792fe3f7ab2f13a0b3))

## [2.14.51](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.50...v2.14.51) (2026-11-09)

### Bug Fixes

* **quality:** judge bracketed SPDX licence expressions ([#818](https://github.com/hyperi-io/hyperi-ci/issues/818)) ([8ec07ee](https://github.com/hyperi-io/hyperi-ci/commit/8ec07ee6441402cce93ce601ec5994edc5380ec7))
* **quality:** skip optional crates named only by weak features ([4a0b343](https://github.com/hyperi-io/hyperi-ci/commit/4a0b343b802ed84244f74cce440e4848f8aaac41)), closes [#819](https://github.com/hyperi-io/hyperi-ci/issues/819)

## [2.14.50](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.49...v2.14.50) (2026-11-09)

### Bug Fixes

* **quality:** read a crate's legacy A/B licence as A OR B ([eadf8f4](https://github.com/hyperi-io/hyperi-ci/commit/eadf8f4cd3e94fc553efdf7b5bb55d0af6fdbf89))

## [2.14.49](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.48...v2.14.49) (2026-11-08)

### Bug Fixes

* **ci:** send every leg to a free runner in free mode ([e37617d](https://github.com/hyperi-io/hyperi-ci/commit/e37617ded70d60c78ddaaa12a866b7a00a6e4582))

## [2.14.48](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.47...v2.14.48) (2026-11-08)

### Bug Fixes

* **quality:** judge a bare BSD classifier from its licence file ([a9cd1a1](https://github.com/hyperi-io/hyperi-ci/commit/a9cd1a1de0129b88a6224e457d7190ef3d0943c7))
* **quality:** let an override pass HyperI's own packages ([8104748](https://github.com/hyperi-io/hyperi-ci/commit/81047483e59deb4427fc553ad1efb1f45ab2af84))
* **quality:** ship the GPL and LGPL texts in LGPL notices ([7f33e64](https://github.com/hyperi-io/hyperi-ci/commit/7f33e64149e29796416b5155a85e1f7ecb15beee))

## [2.14.47](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.46...v2.14.47) (2026-11-05)

### Bug Fixes

* **quality:** record the hyperi-ci version in licenses.json ([2560a9b](https://github.com/hyperi-io/hyperi-ci/commit/2560a9ba7d875a21c40da025a17a9a083939e8e3))

## [2.14.46](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.45...v2.14.46) (2026-11-05)

### Bug Fixes

* **quality:** list all shipped packages and map BSD aliases ([787ae17](https://github.com/hyperi-io/hyperi-ci/commit/787ae17a33a1992e38d78eec1056afcaae0f9658))

## [2.14.45](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.44...v2.14.45) (2026-11-05)

### Bug Fixes

* **deps:** update github-actions ([#801](https://github.com/hyperi-io/hyperi-ci/issues/801)) ([bf5aa98](https://github.com/hyperi-io/hyperi-ci/commit/bf5aa98b4fbc3c0d149cee46143549ca4dee352f))
* **quality:** generate THIRD-PARTY-NOTICES from the lock ([ed4a2bf](https://github.com/hyperi-io/hyperi-ci/commit/ed4a2bf659b4f0c7e5f92c462cf66e367e8515fa))
* **quality:** judge copied-in source files against the licence policy ([7f91090](https://github.com/hyperi-io/hyperi-ci/commit/7f91090c1fa5340f0403238807b255df28fad694))
* **quality:** judge npm dependency licences against the policy table ([04df8c5](https://github.com/hyperi-io/hyperi-ci/commit/04df8c527abec92ed8f57ad9deb41360c696b588))
* **quality:** judge Python dependency licences against a policy table ([721a781](https://github.com/hyperi-io/hyperi-ci/commit/721a781b4b86977b6cbd6af7c707a1f6215c6670))
* **quality:** judge Rust crate licences against the policy table ([7d9436d](https://github.com/hyperi-io/hyperi-ci/commit/7d9436d25ebe0bdd4bdbf0b40349069db3643495))

## [2.14.44](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.43...v2.14.44) (2026-11-03)

### Bug Fixes

* **check:** run one local check at a time per host ([#802](https://github.com/hyperi-io/hyperi-ci/issues/802)) ([7df3755](https://github.com/hyperi-io/hyperi-ci/commit/7df37558425369ec144e63ae8b7ecfec39c118ff))
* **workflows:** keep a repo's runner on Renovate PRs ([#800](https://github.com/hyperi-io/hyperi-ci/issues/800)) ([7a9288d](https://github.com/hyperi-io/hyperi-ci/commit/7a9288d73643fcc1012a86006b99f7ff11d46f78))

## [2.14.43](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.42...v2.14.43) (2026-11-01)

### Bug Fixes

* **quality:** find compose files kept in a compose/ directory ([#795](https://github.com/hyperi-io/hyperi-ci/issues/795)) ([11494c7](https://github.com/hyperi-io/hyperi-ci/commit/11494c7026ba879813bb9c43d1522b314d51e382))
* refuse a publish the declared classification forbids ([#793](https://github.com/hyperi-io/hyperi-ci/issues/793)) ([c745748](https://github.com/hyperi-io/hyperi-ci/commit/c745748ec7f18051bab9344da16ce5c40ee79d26))
* **release-notes:** print notes with portable shell ([#798](https://github.com/hyperi-io/hyperi-ci/issues/798)) ([8d3245c](https://github.com/hyperi-io/hyperi-ci/commit/8d3245cfccb282fdf95886752ea0b0b7d235e1e8))
* **rust:** find cargo subcommands where cargo does ([#797](https://github.com/hyperi-io/hyperi-ci/issues/797)) ([2d4f29c](https://github.com/hyperi-io/hyperi-ci/commit/2d4f29c864ea3e9a82cd6bd2ac843654e0bb9a6e))
* **rust:** install unixODBC for crates that link odbc-sys ([#796](https://github.com/hyperi-io/hyperi-ci/issues/796)) ([3e42a85](https://github.com/hyperi-io/hyperi-ci/commit/3e42a85d902b7191b9b0030a575453a70a250982))
* **security:** keep repo files out of the release token's reach ([#790](https://github.com/hyperi-io/hyperi-ci/issues/790)) ([3df086d](https://github.com/hyperi-io/hyperi-ci/commit/3df086de18294b53c3560379a1f1c1f81d46cfe4))

## [2.14.42](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.41...v2.14.42) (2026-11-01)

### Bug Fixes

* **deps:** bump the static-libs pins from upstream with no cooldown ([#789](https://github.com/hyperi-io/hyperi-ci/issues/789)) ([0ab099d](https://github.com/hyperi-io/hyperi-ci/commit/0ab099d42924adf18e010d5f41f5b077153b1bb0))
* stamp every version spelling, read Go env, keep edited notes ([#792](https://github.com/hyperi-io/hyperi-ci/issues/792)) ([b77e7f9](https://github.com/hyperi-io/hyperi-ci/commit/b77e7f99ded985d8b4ba52656a2c4fcc060fcd16))

## [2.14.41](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.40...v2.14.41) (2026-11-01)

### Bug Fixes

* **rust:** build static librdkafka and OpenSSL for the Rust apps ([#787](https://github.com/hyperi-io/hyperi-ci/issues/787)) ([a48d2e1](https://github.com/hyperi-io/hyperi-ci/commit/a48d2e1572174f0f3839a8e516f11e575c765e52))
* **rust:** link the static-libs release when an app opts in ([#788](https://github.com/hyperi-io/hyperi-ci/issues/788)) ([6025be3](https://github.com/hyperi-io/hyperi-ci/commit/6025be3425139a643555f2bbc837384e8a2ea9c9))

## [2.14.40](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.39...v2.14.40) (2026-10-31)

### Bug Fixes

* **container:** refuse to tag a leg not proven native ([#785](https://github.com/hyperi-io/hyperi-ci/issues/785)) ([2871996](https://github.com/hyperi-io/hyperi-ci/commit/2871996ad3219c4639483d9d343b16db2fee69ae))
* **test:** export the test tier and print the harness log ([#784](https://github.com/hyperi-io/hyperi-ci/issues/784)) ([83960e0](https://github.com/hyperi-io/hyperi-ci/commit/83960e0c29092511dc9f580ee0c983c646d309cb))

## [2.14.39](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.38...v2.14.39) (2026-10-31)

### Bug Fixes

* **container:** rebuild a published image whose provenance shows emulation ([#782](https://github.com/hyperi-io/hyperi-ci/issues/782)) ([c6cf91c](https://github.com/hyperi-io/hyperi-ci/commit/c6cf91cd92b55c08cdaffa4a4acf6c9ed4ccb672))
* harden curl fetches and the fleet sweep verdict ([#783](https://github.com/hyperi-io/hyperi-ci/issues/783)) ([0b34a46](https://github.com/hyperi-io/hyperi-ci/commit/0b34a466827cb940ed5a5f3c60e48f9353f71774))
* **rust:** keep the build's cargo jobs in the runner-fit recommendation ([#780](https://github.com/hyperi-io/hyperi-ci/issues/780)) ([acf4575](https://github.com/hyperi-io/hyperi-ci/commit/acf457536abae94018438f45d37643522656a573))
* **test:** let pytest -n auto honour the worker overrides and the 16 cap ([#779](https://github.com/hyperi-io/hyperi-ci/issues/779)) ([1b2daa1](https://github.com/hyperi-io/hyperi-ci/commit/1b2daa1c60d41313448e84dd9bbcc9a5643081a3))

## [2.14.38](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.37...v2.14.38) (2026-10-31)

### Bug Fixes

* **ci:** read slow fleet sweep runs under a fresh token, and call a timeout inconclusive ([#775](https://github.com/hyperi-io/hyperi-ci/issues/775)) ([4e42fde](https://github.com/hyperi-io/hyperi-ci/commit/4e42fdeb7a380ff2c137b92f7bddba9127f9902f))
* **container:** build each arch on its own runner and merge by digest ([#769](https://github.com/hyperi-io/hyperi-ci/issues/769)) ([12836e9](https://github.com/hyperi-io/hyperi-ci/commit/12836e9de3ec1d0f3e4f3f9bcf805fe20f4cb55d)), closes [#709](https://github.com/hyperi-io/hyperi-ci/issues/709)
* **container:** refuse a CI image build for a platform the runner is not ([#778](https://github.com/hyperi-io/hyperi-ci/issues/778)) ([b1b2665](https://github.com/hyperi-io/hyperi-ci/commit/b1b266508e95419ab07776ceac5088f9f02bf540))
* **init:** scaffold a nightly full-tier schedule into ci.yml ([#777](https://github.com/hyperi-io/hyperi-ci/issues/777)) ([f6dbdd2](https://github.com/hyperi-io/hyperi-ci/commit/f6dbdd24762ed370b6d064b75581471c89fd08c7))
* **release:** block the tag when Container dies before it resolves ([#766](https://github.com/hyperi-io/hyperi-ci/issues/766)) ([75c9f65](https://github.com/hyperi-io/hyperi-ci/commit/75c9f65af463580e607cc0fc060caf9fdc3732f7)), closes [#764](https://github.com/hyperi-io/hyperi-ci/issues/764)
* **rust:** install cargo tools from $HOME, not the project ([#774](https://github.com/hyperi-io/hyperi-ci/issues/774)) ([37a1337](https://github.com/hyperi-io/hyperi-ci/commit/37a1337a6d5cd562339d03c67b7ab59c49d74d66))
* **tools:** pin clickhouse as a native tool ([#776](https://github.com/hyperi-io/hyperi-ci/issues/776)) ([cca23bd](https://github.com/hyperi-io/hyperi-ci/commit/cca23bddd35aa2bfbe514149bbdb66024e0e9fa4))

## [2.14.37](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.36...v2.14.37) (2026-10-31)

### Bug Fixes

* **ci:** mint the fleet sweep's token after the canary wait ([#771](https://github.com/hyperi-io/hyperi-ci/issues/771)) ([c4c85d8](https://github.com/hyperi-io/hyperi-ci/commit/c4c85d82ffa68db905d570fbfe90fd9f098ec0d0))
* **container:** add plan, leg and merge build modes ([#768](https://github.com/hyperi-io/hyperi-ci/issues/768)) ([e1eb8bd](https://github.com/hyperi-io/hyperi-ci/commit/e1eb8bd5bf917bfebcce8ee93962cb781caa7735)), closes [#709](https://github.com/hyperi-io/hyperi-ci/issues/709)
* **rust:** record each Build's runner fit ([#767](https://github.com/hyperi-io/hyperi-ci/issues/767)) ([9b623dc](https://github.com/hyperi-io/hyperi-ci/commit/9b623dc2de365dd4c31f51a667360b21902aa918))
* **test:** let the pytest plugin answer -n auto before xdist does ([#770](https://github.com/hyperi-io/hyperi-ci/issues/770)) ([78c855e](https://github.com/hyperi-io/hyperi-ci/commit/78c855e2b237ce8bdd17a3945f031ece41f0f14f))

## [2.14.36](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.35...v2.14.36) (2026-10-30)

### Bug Fixes

* **rust:** compile Rust tests under each feature alone ([#763](https://github.com/hyperi-io/hyperi-ci/issues/763)) ([cbbe66e](https://github.com/hyperi-io/hyperi-ci/commit/cbbe66e32311d4522d2c0f0cccd1a050772b2070))
* **rust:** give the arm64 parity build its own runner ([#756](https://github.com/hyperi-io/hyperi-ci/issues/756)) ([0013cbd](https://github.com/hyperi-io/hyperi-ci/commit/0013cbd9f02500841d39d396a89a246d5e761beb))
* **rust:** keep target/ out of the Build cargo cache ([#755](https://github.com/hyperi-io/hyperi-ci/issues/755)) ([37df000](https://github.com/hyperi-io/hyperi-ci/commit/37df00032e13481ff2cdba47a5d255e059670d06))
* **rust:** log the Build's peak memory after each heavy phase ([#765](https://github.com/hyperi-io/hyperi-ci/issues/765)) ([16917e2](https://github.com/hyperi-io/hyperi-ci/commit/16917e21ccec75bd08827bfebc8bc5a60ac5e997))
* **rust:** warn when the PGO workload builds its driver on the clock ([#754](https://github.com/hyperi-io/hyperi-ci/issues/754)) ([1ee47d6](https://github.com/hyperi-io/hyperi-ci/commit/1ee47d68f6199b6a62a1dd68d51e0ff3ebb7a1cc))
* **test:** size a bare pytest -n auto by free CPU and memory ([#757](https://github.com/hyperi-io/hyperi-ci/issues/757)) ([0993232](https://github.com/hyperi-io/hyperi-ci/commit/09932326146570532072530774f329c71ada1ee7))

## [2.14.35](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.34...v2.14.35) (2026-10-29)

### Bug Fixes

* **security:** keep the gitleaks key away from build scripts ([#753](https://github.com/hyperi-io/hyperi-ci/issues/753)) ([24f3362](https://github.com/hyperi-io/hyperi-ci/commit/24f3362d075801bcec470a3b398099ff1297730f))

## [2.14.34](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.33...v2.14.34) (2026-10-29)

### Bug Fixes

* **ci:** pass the Docker Hub mirror to tests on runners that reach it ([#750](https://github.com/hyperi-io/hyperi-ci/issues/750)) ([1e22bbe](https://github.com/hyperi-io/hyperi-ci/commit/1e22bbe453d912e2ea2c380438f220eceab4e910))
* **rust:** let a caller pick the arm64 build runner ([#748](https://github.com/hyperi-io/hyperi-ci/issues/748)) ([c4425cc](https://github.com/hyperi-io/hyperi-ci/commit/c4425cc61c03741ac17b89802826f5672fc4e757))
* **rust:** log the host CPU model beside the cargo job count ([#752](https://github.com/hyperi-io/hyperi-ci/issues/752)) ([427ce1e](https://github.com/hyperi-io/hyperi-ci/commit/427ce1e9c33749a23ba358cd07c87dd3187f5392))

## [2.14.33](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.32...v2.14.33) (2026-10-29)

### Bug Fixes

* **ci:** install uv on any runner that lacks it, not only GitHub-hosted ([#746](https://github.com/hyperi-io/hyperi-ci/issues/746)) ([5325533](https://github.com/hyperi-io/hyperi-ci/commit/5325533307edaba56ce946e28261e456e0be9ffd))
* **rust:** bolt the PGO binary in place, two compiles instead of four ([#745](https://github.com/hyperi-io/hyperi-ci/issues/745)) ([bba79d1](https://github.com/hyperi-io/hyperi-ci/commit/bba79d13fe000dfd6ef4146cf60e75e3992fe250)), closes [#743](https://github.com/hyperi-io/hyperi-ci/issues/743)
* **rust:** fail a binary that needs newer glibc than its runtime image ([#747](https://github.com/hyperi-io/hyperi-ci/issues/747)) ([e269a55](https://github.com/hyperi-io/hyperi-ci/commit/e269a553201c528c51c41395787933bf92415ef3))

## [2.14.32](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.31...v2.14.32) (2026-10-28)

### Bug Fixes

* **docs:** install the pinned mermaid tree locally when node is present ([#741](https://github.com/hyperi-io/hyperi-ci/issues/741)) ([78af2ce](https://github.com/hyperi-io/hyperi-ci/commit/78af2cee37ea937157da2be77aef1705748b8f65))

## [2.14.31](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.30...v2.14.31) (2026-10-27)

### Bug Fixes

* **test:** floor local worker count at an eighth of the CPUs ([#740](https://github.com/hyperi-io/hyperi-ci/issues/740)) ([f5ec0c8](https://github.com/hyperi-io/hyperi-ci/commit/f5ec0c84d9c13c130b300bdf84619237572d872c))

## [2.14.30](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.29...v2.14.30) (2026-10-27)

### Bug Fixes

* **test:** size parallel test workers from free CPU and memory, on by default ([#736](https://github.com/hyperi-io/hyperi-ci/issues/736)) ([947eb15](https://github.com/hyperi-io/hyperi-ci/commit/947eb1504c907f9730d99fca5f36e9a4af90baf3)), closes [#732](https://github.com/hyperi-io/hyperi-ci/issues/732)

## [2.14.29](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.28...v2.14.29) (2026-10-25)

### Bug Fixes

* **init:** caller passes named secrets and declares permissions ([#737](https://github.com/hyperi-io/hyperi-ci/issues/737)) ([fb09903](https://github.com/hyperi-io/hyperi-ci/commit/fb09903061b26fcd7ba8485d0950c23211c54031)), closes [#734](https://github.com/hyperi-io/hyperi-ci/issues/734)

## [2.14.28](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.27...v2.14.28) (2026-10-25)

### Bug Fixes

* **labels:** labels --check exits 2 when the org .github manifest can't be read ([#735](https://github.com/hyperi-io/hyperi-ci/issues/735)) ([9d70e48](https://github.com/hyperi-io/hyperi-ci/commit/9d70e48c77dc8e23ed5cdf50680d19c913ac474b)), closes [#733](https://github.com/hyperi-io/hyperi-ci/issues/733)

## [2.14.27](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.26...v2.14.27) (2026-10-24)

### Bug Fixes

* **labels:** read the label manifest from the org's .github repo ([#731](https://github.com/hyperi-io/hyperi-ci/issues/731)) ([3eef97a](https://github.com/hyperi-io/hyperi-ci/commit/3eef97aed9438883c21e157ae46ac4afd03567d7))

## [2.14.26](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.25...v2.14.26) (2026-10-24)

### Bug Fixes

* **deployment:** pick a workspace member that builds a binary ([#730](https://github.com/hyperi-io/hyperi-ci/issues/730)) ([ddbace2](https://github.com/hyperi-io/hyperi-ci/commit/ddbace223f68d7289742ef734e9db7cfb85d3b9c))

## [2.14.25](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.24...v2.14.25) (2026-10-23)

### Bug Fixes

* **ci:** save the uv cache from one job per run ([#726](https://github.com/hyperi-io/hyperi-ci/issues/726)) ([2c2ea5a](https://github.com/hyperi-io/hyperi-ci/commit/2c2ea5ad13c4529dedf7c8782f81b938b34e9a1b))
* **labels:** flag open issues that still carry a retired label ([#728](https://github.com/hyperi-io/hyperi-ci/issues/728)) ([55b1999](https://github.com/hyperi-io/hyperi-ci/commit/55b1999ab9b1ea017caed33f59e3d201949aca5e))

## [2.14.24](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.23...v2.14.24) (2026-10-22)

### Bug Fixes

* **deps:** move markdown-it to 15.0.3 in the node tools ([#724](https://github.com/hyperi-io/hyperi-ci/issues/724)) ([c6d579c](https://github.com/hyperi-io/hyperi-ci/commit/c6d579c6f0f28c3a3fcf9c683e565318098136d8))
* **release:** never cancel a release run part way through ([#723](https://github.com/hyperi-io/hyperi-ci/issues/723)) ([1d12440](https://github.com/hyperi-io/hyperi-ci/commit/1d12440f0e9c069949bade3aea714045a0d5ea2b)), closes [#717](https://github.com/hyperi-io/hyperi-ci/issues/717)

## [2.14.23](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.22...v2.14.23) (2026-10-21)

### Bug Fixes

* **release:** find a release's issues when tag-head made its tag ([#722](https://github.com/hyperi-io/hyperi-ci/issues/722)) ([433d8cd](https://github.com/hyperi-io/hyperi-ci/commit/433d8cddd72fda2d7d4cc70458c910bf95f716f5)), closes [#718](https://github.com/hyperi-io/hyperi-ci/issues/718)

## [2.14.22](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.21...v2.14.22) (2026-10-21)

### Bug Fixes

* **labels:** report stale release horizons ([#721](https://github.com/hyperi-io/hyperi-ci/issues/721)) ([32a648b](https://github.com/hyperi-io/hyperi-ci/commit/32a648b33558e6048771a81a7ca2ac60ad7a3a1d))

## [2.14.21](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.20...v2.14.21) (2026-10-21)

### Bug Fixes

* **labels:** add next-major and program release horizons ([#720](https://github.com/hyperi-io/hyperi-ci/issues/720)) ([be57f9e](https://github.com/hyperi-io/hyperi-ci/commit/be57f9e436aa3347200409a55f947158e8eadace))

## [2.14.20](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.19...v2.14.20) (2026-10-21)

### Bug Fixes

* **release:** build and tag the commit the run started on ([#719](https://github.com/hyperi-io/hyperi-ci/issues/719)) ([d38b8c1](https://github.com/hyperi-io/hyperi-ci/commit/d38b8c12278a7bc9644c4b0fed0d5f36c9a18204)), closes [#714](https://github.com/hyperi-io/hyperi-ci/issues/714)

## [2.14.19](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.18...v2.14.19) (2026-10-20)

### Bug Fixes

* **security:** audit the project lock, not pip-audit's own environment ([#715](https://github.com/hyperi-io/hyperi-ci/issues/715)) ([d244a53](https://github.com/hyperi-io/hyperi-ci/commit/d244a53941b2a575fa53daef077d3fd646c01fe6))

## [2.14.18](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.17...v2.14.18) (2026-10-20)

### Bug Fixes

* **security:** release with the central semantic-release config only ([#713](https://github.com/hyperi-io/hyperi-ci/issues/713)) ([860e6df](https://github.com/hyperi-io/hyperi-ci/commit/860e6df22f4e9e033a4b4f634bb3fd68ff7145f0)), closes [#37](https://github.com/hyperi-io/hyperi-ci/issues/37) [#413](https://github.com/hyperi-io/hyperi-ci/issues/413)

## [2.14.17](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.16...v2.14.17) (2026-10-18)

### Bug Fixes

* **python:** keep the repo's ruff ignores in the docstring and security passes ([#710](https://github.com/hyperi-io/hyperi-ci/issues/710)) ([442b7a3](https://github.com/hyperi-io/hyperi-ci/commit/442b7a3b402db680c5691bc5a1c7b1dbb0dbb76b))

## [2.14.16](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.15...v2.14.16) (2026-10-16)

### Bug Fixes

* **commits:** validate and gate a fork on its first-parent commits ([#708](https://github.com/hyperi-io/hyperi-ci/issues/708)) ([2822b3a](https://github.com/hyperi-io/hyperi-ci/commit/2822b3a9cc66689273eeafcf86ec959c3ead7efa))
* **labels:** fail a remote area read instead of reporting no areas ([#707](https://github.com/hyperi-io/hyperi-ci/issues/707)) ([f2b14a9](https://github.com/hyperi-io/hyperi-ci/commit/f2b14a9058a1eaba77afcb0408df44d858707dfc))

## [2.14.15](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.14...v2.14.15) (2026-10-15)

### Bug Fixes

* add issue label manifest and labels --check ([#705](https://github.com/hyperi-io/hyperi-ci/issues/705)) ([3e23e46](https://github.com/hyperi-io/hyperi-ci/commit/3e23e461c257b9ce008d92a91ecee02571af2eb6))
* **cli:** say hyperi-ci never uploads --sarif output ([#706](https://github.com/hyperi-io/hyperi-ci/issues/706)) ([c54f36b](https://github.com/hyperi-io/hyperi-ci/commit/c54f36bc7871e58dc6198f84c5dd33baa3780fc2))

## [2.14.14](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.13...v2.14.14) (2026-10-15)

### Bug Fixes

* **quality:** file-level excludes, compose overlays, and quieter notice-only gates ([#703](https://github.com/hyperi-io/hyperi-ci/issues/703)) ([06642d4](https://github.com/hyperi-io/hyperi-ci/commit/06642d4f463f3bc56a8ffb7091a52fd2ca3929f1))

## [2.14.13](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.12...v2.14.13) (2026-10-15)

### Bug Fixes

* **release:** warn about a missing prepare job only where repo code runs ([#702](https://github.com/hyperi-io/hyperi-ci/issues/702)) ([178fd60](https://github.com/hyperi-io/hyperi-ci/commit/178fd60270dc884580a28e9102fb1307db854974))

## [2.14.12](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.11...v2.14.12) (2026-10-14)

### Bug Fixes

* **classification:** read alpha and spike as internal ([#700](https://github.com/hyperi-io/hyperi-ci/issues/700)) ([85e337b](https://github.com/hyperi-io/hyperi-ci/commit/85e337b6e53471de4bbb5ee559d1ff2f0afc498a))
* **python:** point a failed format check at the unmasked local diff ([#701](https://github.com/hyperi-io/hyperi-ci/issues/701)) ([869de50](https://github.com/hyperi-io/hyperi-ci/commit/869de5037d811cebcf7f7e21e229687fc2bed9b4))

## [2.14.11](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.10...v2.14.11) (2026-10-14)

### Bug Fixes

* **python:** report a gate with no source to scan as info, not a warning ([#699](https://github.com/hyperi-io/hyperi-ci/issues/699)) ([e64fc11](https://github.com/hyperi-io/hyperi-ci/commit/e64fc114401b61cf639ecf3b705b959ce06023e5))

## [2.14.10](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.9...v2.14.10) (2026-10-14)

### Bug Fixes

* **ci:** gate main on the files a merge changes, and warn on unreleased work by age ([#696](https://github.com/hyperi-io/hyperi-ci/issues/696)) ([e5171ed](https://github.com/hyperi-io/hyperi-ci/commit/e5171edf6b6397233b047488e93c008636304c9c))
* **deps:** pin the AWS CLI release the R2 publish installs ([#694](https://github.com/hyperi-io/hyperi-ci/issues/694)) ([1c7870c](https://github.com/hyperi-io/hyperi-ci/commit/1c7870c918437b025d42d6aecdfb1a4166504d22))
* **init:** start new projects on the alpha channel ([#697](https://github.com/hyperi-io/hyperi-ci/issues/697)) ([791f883](https://github.com/hyperi-io/hyperi-ci/commit/791f8833bed55fb7fa3e13dbfb66f97d2f93735f))
* **release:** upload to R2 latest/ before pruning stale keys ([#695](https://github.com/hyperi-io/hyperi-ci/issues/695)) ([b126094](https://github.com/hyperi-io/hyperi-ci/commit/b126094fcb23f8bb61972ea9ea42a3772ed59aef))

## [2.14.9](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.8...v2.14.9) (2026-10-14)

### Bug Fixes

* **init:** pin Python in the scaffolded commit-msg hook's uvx call ([#692](https://github.com/hyperi-io/hyperi-ci/issues/692)) ([f0229cd](https://github.com/hyperi-io/hyperi-ci/commit/f0229cd193912295fee96603be810d17069fe520))
* **release:** use the classic S3 client for R2 so latest/ cleans again ([#693](https://github.com/hyperi-io/hyperi-ci/issues/693)) ([e495542](https://github.com/hyperi-io/hyperi-ci/commit/e4955423e3170fabcef07c9be147f3ca34028061))

## [2.14.8](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.7...v2.14.8) (2026-10-14)

### Bug Fixes

* **ci:** report a skipped gate on main as a notice ([#687](https://github.com/hyperi-io/hyperi-ci/issues/687)) ([502c8c8](https://github.com/hyperi-io/hyperi-ci/commit/502c8c8e9edfcc50e4a4ca7f6a8db1711b015a61))
* **release:** install Rust native deps after the toolchain ([#685](https://github.com/hyperi-io/hyperi-ci/issues/685)) ([76da2de](https://github.com/hyperi-io/hyperi-ci/commit/76da2de991e6d3ae8681296447a62cd6d99d0f0d))
* **rust:** run semver checks on stable, not the project's toolchain pin ([#689](https://github.com/hyperi-io/hyperi-ci/issues/689)) ([160007a](https://github.com/hyperi-io/hyperi-ci/commit/160007abbde04e0a9a225792378ca3b7debd4822))

## [2.14.7](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.6...v2.14.7) (2026-10-14)

### Bug Fixes

* **release:** install native deps before the Rust semver check ([#682](https://github.com/hyperi-io/hyperi-ci/issues/682)) ([4378c03](https://github.com/hyperi-io/hyperi-ci/commit/4378c033ad704a92021c8bedc9987f4d757f72f0))
* **rust:** fail the release when semver checks reach no verdict ([#684](https://github.com/hyperi-io/hyperi-ci/issues/684)) ([304651f](https://github.com/hyperi-io/hyperi-ci/commit/304651f4b2d8685242735f2ce04f0ef31d40892a))

## [2.14.6](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.5...v2.14.6) (2026-10-13)

### Bug Fixes

* **ci:** flag nested internal workflows the rehearsal never runs ([#680](https://github.com/hyperi-io/hyperi-ci/issues/680)) ([642ea02](https://github.com/hyperi-io/hyperi-ci/commit/642ea0274999cc54b544b8c5adc7c29b171bcce1))
* **deps:** trust only a single pinned primary key in apt keyrings ([#679](https://github.com/hyperi-io/hyperi-ci/issues/679)) ([6e71e29](https://github.com/hyperi-io/hyperi-ci/commit/6e71e2949893234c73125d201c1cd05f9c4dbbc1))
* **rust:** name the compiler error when semver checks reach no verdict ([#681](https://github.com/hyperi-io/hyperi-ci/issues/681)) ([0ca15ae](https://github.com/hyperi-io/hyperi-ci/commit/0ca15aede98d5a0f3586ed36b15d3dc5f732f0a5))

## [2.14.5](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.4...v2.14.5) (2026-10-13)

### Bug Fixes

* **quality:** name oxlint, Oxfmt and Vite+ in the TypeScript gate ([#674](https://github.com/hyperi-io/hyperi-ci/issues/674)) ([9aecc3c](https://github.com/hyperi-io/hyperi-ci/commit/9aecc3cec6575839e970839a96ddedcfaaf2f3a7)), closes [#672](https://github.com/hyperi-io/hyperi-ci/issues/672)

## [2.14.4](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.3...v2.14.4) (2026-10-13)

### Bug Fixes

* **ci:** keep one rolling pin-bump PR from the versions audit ([#677](https://github.com/hyperi-io/hyperi-ci/issues/677)) ([ff1ec91](https://github.com/hyperi-io/hyperi-ci/commit/ff1ec9141af5d4775a597f1774f553d3c87481e8))
* **release:** point a missing release key at the caller's secrets list ([#676](https://github.com/hyperi-io/hyperi-ci/issues/676)) ([968f8de](https://github.com/hyperi-io/hyperi-ci/commit/968f8de77d27e6d5d88742cc9fbbb44efeeb0bf2))

## [2.14.3](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.2...v2.14.3) (2026-10-12)

### Bug Fixes

* **deps:** bump checkov to 3.3.23 ([#675](https://github.com/hyperi-io/hyperi-ci/issues/675)) ([f8bf879](https://github.com/hyperi-io/hyperi-ci/commit/f8bf8794a1553cfe553b9822ac556dbf2abc5fac))

## [2.14.2](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.1...v2.14.2) (2026-10-12)

### Bug Fixes

* **deps:** bump the pins the versions audit flagged ([#668](https://github.com/hyperi-io/hyperi-ci/issues/668)) ([bbfece0](https://github.com/hyperi-io/hyperi-ci/commit/bbfece06e5c90402d2c5bbf9d54a267c578305c9))

## [2.14.1](https://github.com/hyperi-io/hyperi-ci/compare/v2.14.0...v2.14.1) (2026-10-11)

### Bug Fixes

* **quality:** resolve lint-docs excludes against the target directory ([#670](https://github.com/hyperi-io/hyperi-ci/issues/670)) ([89e545f](https://github.com/hyperi-io/hyperi-ci/commit/89e545fb9d9abc9b482012d8b61bca5bde0c7320)), closes [#669](https://github.com/hyperi-io/hyperi-ci/issues/669)
* **quality:** stop cargo-flags warning on a local-only [build] fallback ([#671](https://github.com/hyperi-io/hyperi-ci/issues/671)) ([17aa387](https://github.com/hyperi-io/hyperi-ci/commit/17aa38710e7636a0ace5e4ea3e558c6b70bac08f))

## [2.14.0](https://github.com/hyperi-io/hyperi-ci/compare/v2.13.22...v2.14.0) (2026-10-10)

### Features

* **quality:** run lint-iac in the quality stage, add iac-ci.yml ([#659](https://github.com/hyperi-io/hyperi-ci/issues/659)) ([74385c7](https://github.com/hyperi-io/hyperi-ci/commit/74385c7b59a91f6b2d9684f70d7a433fa2e61b04))

### Bug Fixes

* **ci:** decide fork mode once, in Plan, and hand it to the release tail ([#666](https://github.com/hyperi-io/hyperi-ci/issues/666)) ([d0028dc](https://github.com/hyperi-io/hyperi-ci/commit/d0028dccbda7314d62872806f639b85da8b93b4d))
* **ci:** stop setup-runtime piping an installer to sh, and its bin-dir warning ([#665](https://github.com/hyperi-io/hyperi-ci/issues/665)) ([bf03bd6](https://github.com/hyperi-io/hyperi-ci/commit/bf03bd6d5d802a00a1305eb7fd4d70e99792cd60))

## [2.13.22](https://github.com/hyperi-io/hyperi-ci/compare/v2.13.21...v2.13.22) (2026-10-10)

### Bug Fixes

* **python:** run tests with every extra synced, as CI does ([#664](https://github.com/hyperi-io/hyperi-ci/issues/664)) ([efea40c](https://github.com/hyperi-io/hyperi-ci/commit/efea40c79c921e79171ff57aa8d1d1ab8dba6b37))
* **typescript:** enable corepack in the user directory when Node's bin is read-only ([#663](https://github.com/hyperi-io/hyperi-ci/issues/663)) ([757bdc3](https://github.com/hyperi-io/hyperi-ci/commit/757bdc33fe163df03b020667172e2a5acdc747d5))

## [2.13.21](https://github.com/hyperi-io/hyperi-ci/compare/v2.13.20...v2.13.21) (2026-10-10)

### Bug Fixes

* **quality:** point checkov chart findings at the chart, and say why checkov failed to start ([#660](https://github.com/hyperi-io/hyperi-ci/issues/660)) ([9501b86](https://github.com/hyperi-io/hyperi-ci/commit/9501b86fee7d1ccb79cd5948294e117efaf3dded)), closes [#658](https://github.com/hyperi-io/hyperi-ci/issues/658)
* **quality:** run uvx tools on the baseline Python, not whatever uv picks ([#661](https://github.com/hyperi-io/hyperi-ci/issues/661)) ([1f5aa03](https://github.com/hyperi-io/hyperi-ci/commit/1f5aa0316471a4ccd59058e3b0e6809ca25a26fd))
* **release:** name classic branch protection when the bot's commit-back is refused ([#662](https://github.com/hyperi-io/hyperi-ci/issues/662)) ([af1adc0](https://github.com/hyperi-io/hyperi-ci/commit/af1adc030f7ed02e3bcf99e2d2e7f2ab5f27e761))

## [2.13.20](https://github.com/hyperi-io/hyperi-ci/compare/v2.13.19...v2.13.20) (2026-10-10)

### Bug Fixes

* **release:** back off and retry longer when the branch keeps moving ([#657](https://github.com/hyperi-io/hyperi-ci/issues/657)) ([b4b4672](https://github.com/hyperi-io/hyperi-ci/commit/b4b467239f1852ebcd2deddbc82ec2b642ec4567)), closes [#241](https://github.com/hyperi-io/hyperi-ci/issues/241) [#531](https://github.com/hyperi-io/hyperi-ci/issues/531)

## [2.13.19](https://github.com/hyperi-io/hyperi-ci/compare/v2.13.18...v2.13.19) (2026-10-10)

### Bug Fixes

* **build:** quiet two release warnings that fired for nothing ([#655](https://github.com/hyperi-io/hyperi-ci/issues/655)) ([cad0131](https://github.com/hyperi-io/hyperi-ci/commit/cad0131f06570eca2fc8626aed502754d7444de0))
* **container:** reuse single-platform images and re-point the other tags ([#656](https://github.com/hyperi-io/hyperi-ci/issues/656)) ([559af0c](https://github.com/hyperi-io/hyperi-ci/commit/559af0c49ed4d04d0ba24ad5114ecefe66d1ccc0)), closes [#649](https://github.com/hyperi-io/hyperi-ci/issues/649)
* **release:** name the cause that applies when the commit-back is refused ([#654](https://github.com/hyperi-io/hyperi-ci/issues/654)) ([dc06f85](https://github.com/hyperi-io/hyperi-ci/commit/dc06f851f16242f2df0186a0602e33726a9cfc67)), closes [dfe-ui#492](https://github.com/hyperi-io/dfe-ui/issues/492) [dfe-loader#241](https://github.com/hyperi-io/dfe-loader/issues/241)

## [2.13.18](https://github.com/hyperi-io/hyperi-ci/compare/v2.13.17...v2.13.18) (2026-10-10)

### Bug Fixes

* **ci:** retry the uv install in python-ci.yml ([#650](https://github.com/hyperi-io/hyperi-ci/issues/650)) ([f84ec00](https://github.com/hyperi-io/hyperi-ci/commit/f84ec008a13dd20bcd82fe4f77424a1068500f5f)), closes [#649](https://github.com/hyperi-io/hyperi-ci/issues/649)
* **push:** apply the fork bump gate on main only ([#652](https://github.com/hyperi-io/hyperi-ci/issues/652)) ([b1ce23a](https://github.com/hyperi-io/hyperi-ci/commit/b1ce23aba0bc4af6e36ae41155502b1316747abb)), closes [#649](https://github.com/hyperi-io/hyperi-ci/issues/649)
* **release:** base a fork's forced bump on its own last release ([#651](https://github.com/hyperi-io/hyperi-ci/issues/651)) ([94c6514](https://github.com/hyperi-io/hyperi-ci/commit/94c65148179b38a8ec327163b5eb471e11c15837)), closes [#642](https://github.com/hyperi-io/hyperi-ci/issues/642)
* **release:** keep upstream issue numbers out of a fork's release comments ([#653](https://github.com/hyperi-io/hyperi-ci/issues/653)) ([599d1b9](https://github.com/hyperi-io/hyperi-ci/commit/599d1b94b108f245abb88373fce5196fecc14ae0)), closes [#NNN](https://github.com/hyperi-io/hyperi-ci/issues/NNN) [#649](https://github.com/hyperi-io/hyperi-ci/issues/649)

## [2.13.17](https://github.com/hyperi-io/hyperi-ci/compare/v2.13.16...v2.13.17) (2026-10-09)

### Bug Fixes

* **check:** make check --strict pass on hyperi-ci's own tree ([#647](https://github.com/hyperi-io/hyperi-ci/issues/647)) ([db85f95](https://github.com/hyperi-io/hyperi-ci/commit/db85f9519f8ddeaee9c51d483e6cd9e0a902764b))
* **release:** keep config --json parseable and fix the review findings in the release path ([#648](https://github.com/hyperi-io/hyperi-ci/issues/648)) ([bbfd823](https://github.com/hyperi-io/hyperi-ci/commit/bbfd823ca6ff5aa34825efa80e069d322ce1841d))

## [2.13.16](https://github.com/hyperi-io/hyperi-ci/compare/v2.13.15...v2.13.16) (2026-10-09)

### Bug Fixes

* **release:** read a fork's own history in the bump gate, forced bump and unreleased warning ([#646](https://github.com/hyperi-io/hyperi-ci/issues/646)) ([97c8bb9](https://github.com/hyperi-io/hyperi-ci/commit/97c8bb9e9748ea4e747bfb1f982e53a17c1871c1)), closes [#642](https://github.com/hyperi-io/hyperi-ci/issues/642)

## [2.13.15](https://github.com/hyperi-io/hyperi-ci/compare/v2.13.14...v2.13.15) (2026-10-09)

### Bug Fixes

* **container:** log a release image lookup that finds no tag ([#645](https://github.com/hyperi-io/hyperi-ci/issues/645)) ([1b687e1](https://github.com/hyperi-io/hyperi-ci/commit/1b687e1db0450ec3dd43c281e26457e141ca092d))
* **release:** replace a branch VERSION no release tag names ([#644](https://github.com/hyperi-io/hyperi-ci/issues/644)) ([e8afe56](https://github.com/hyperi-io/hyperi-ci/commit/e8afe56142cf56c009a8a067d2adf046aaeec515))
* **release:** version a fork from its own first-parent commits ([#643](https://github.com/hyperi-io/hyperi-ci/issues/643)) ([c058d9b](https://github.com/hyperi-io/hyperi-ci/commit/c058d9b237668651c96b7c505582e2dcf2e770ea))

## [2.13.14](https://github.com/hyperi-io/hyperi-ci/compare/v2.13.13...v2.13.14) (2026-10-09)

### Bug Fixes

* **cli:** resolve check -C once so later stages find the directory ([#639](https://github.com/hyperi-io/hyperi-ci/issues/639)) ([2af161a](https://github.com/hyperi-io/hyperi-ci/commit/2af161adb5e2acbb944b0f725abca93bdd50f9fd))
* **container:** reuse the image a release already published instead of moving its tag ([#640](https://github.com/hyperi-io/hyperi-ci/issues/640)) ([84edb05](https://github.com/hyperi-io/hyperi-ci/commit/84edb050b32aeb7db4bbc05befaff6966365beac))

## [2.13.13](https://github.com/hyperi-io/hyperi-ci/compare/v2.13.12...v2.13.13) (2026-10-09)

### Bug Fixes

* **ci:** retry the uv install on hosted runners ([#634](https://github.com/hyperi-io/hyperi-ci/issues/634)) ([31bb92b](https://github.com/hyperi-io/hyperi-ci/commit/31bb92b775bb22998f80409ed80a3c66d3bed91e))

## [2.13.12](https://github.com/hyperi-io/hyperi-ci/compare/v2.13.11...v2.13.12) (2026-10-09)

### Bug Fixes

* **ci:** let an explicit-secrets caller pass GH_APP_PRIVATE_KEY ([#636](https://github.com/hyperi-io/hyperi-ci/issues/636)) ([42adcb4](https://github.com/hyperi-io/hyperi-ci/commit/42adcb49f73870b31931d0c94a91da0a65e8dd20))
* **release:** do not claim a new GHCR chart package is private ([#635](https://github.com/hyperi-io/hyperi-ci/issues/635)) ([fb3f361](https://github.com/hyperi-io/hyperi-ci/commit/fb3f3618a9a8a79c25c50e9198216c025c571af4))
* **release:** read workspace-inherited features in the emit producer check ([#637](https://github.com/hyperi-io/hyperi-ci/issues/637)) ([f41450e](https://github.com/hyperi-io/hyperi-ci/commit/f41450e797ddc86ac1d0c036ea6fe577027ee573))

## [2.13.11](https://github.com/hyperi-io/hyperi-ci/compare/v2.13.10...v2.13.11) (2026-10-09)

### Bug Fixes

* **build:** drop the cross-compile sysroot path and unused toolchains ([#632](https://github.com/hyperi-io/hyperi-ci/issues/632)) ([a6fe61f](https://github.com/hyperi-io/hyperi-ci/commit/a6fe61fed7278cb31d02ee8f7ebd3530ca664e0d))

## [2.13.10](https://github.com/hyperi-io/hyperi-ci/compare/v2.13.9...v2.13.10) (2026-10-09)

### Bug Fixes

* **quality:** drop pyright and bandit from the Python gate ([#631](https://github.com/hyperi-io/hyperi-ci/issues/631)) ([09f7e47](https://github.com/hyperi-io/hyperi-ci/commit/09f7e47e2c332ffe81430f22457d358b8e1eed21))

## [2.13.9](https://github.com/hyperi-io/hyperi-ci/compare/v2.13.8...v2.13.9) (2026-10-09)

### Bug Fixes

* **ci:** hold the fleet sweep while the runner-image canary runs ([#609](https://github.com/hyperi-io/hyperi-ci/issues/609)) ([8ad49c6](https://github.com/hyperi-io/hyperi-ci/commit/8ad49c67a18ee34adbf67e0ed3b136ea1a6bcd11)), closes [#608](https://github.com/hyperi-io/hyperi-ci/issues/608)
* **ci:** pin semantic-release core and check its plugins ([#629](https://github.com/hyperi-io/hyperi-ci/issues/629)) ([61ff131](https://github.com/hyperi-io/hyperi-ci/commit/61ff131dfca4bb34c279bc1209407070dc8ff2ab))

## [2.13.8](https://github.com/hyperi-io/hyperi-ci/compare/v2.13.7...v2.13.8) (2026-10-09)

### Bug Fixes

* **release:** assemble and push the contract chart in the release tail ([#625](https://github.com/hyperi-io/hyperi-ci/issues/625)) ([8c90459](https://github.com/hyperi-io/hyperi-ci/commit/8c9045939fba9ede6c4611def4257908c4231804))

## [2.13.7](https://github.com/hyperi-io/hyperi-ci/compare/v2.13.6...v2.13.7) (2026-10-08)

### Bug Fixes

* **bootstrap:** pin rustup, nvm and Go in the image bake ([#628](https://github.com/hyperi-io/hyperi-ci/issues/628)) ([8dba464](https://github.com/hyperi-io/hyperi-ci/commit/8dba46470f47406f1842eca8daf30207473701f0)), closes [#537](https://github.com/hyperi-io/hyperi-ci/issues/537)

## [2.13.6](https://github.com/hyperi-io/hyperi-ci/compare/v2.13.5...v2.13.6) (2026-10-08)

### Bug Fixes

* **config:** declare release.channel in defaults.yaml ([#622](https://github.com/hyperi-io/hyperi-ci/issues/622)) ([5910770](https://github.com/hyperi-io/hyperi-ci/commit/591077027e421a5d3602d82c0c6a1520217374ea))
* **config:** read defaults from defaults.yaml, not inline fallbacks ([#621](https://github.com/hyperi-io/hyperi-ci/issues/621)) ([1ebd14d](https://github.com/hyperi-io/hyperi-ci/commit/1ebd14d03dd1b4dad31ce6494ba2f15b312f84fa))
* **config:** reject a non-mapping config section instead of reading past it ([#623](https://github.com/hyperi-io/hyperi-ci/issues/623)) ([b9ec9d8](https://github.com/hyperi-io/hyperi-ci/commit/b9ec9d8121e739551ba07173e0449374157af0b0))
* **quality:** surface warn-mode findings as warnings in every gate ([#620](https://github.com/hyperi-io/hyperi-ci/issues/620)) ([654a96c](https://github.com/hyperi-io/hyperi-ci/commit/654a96c36c07a478efcda7b9c749de70a7a4e04f))

## [2.13.5](https://github.com/hyperi-io/hyperi-ci/compare/v2.13.4...v2.13.5) (2026-10-08)

### Bug Fixes

* **container:** retry the build when an apt mirror is mid-sync ([#612](https://github.com/hyperi-io/hyperi-ci/issues/612)) ([ba92aee](https://github.com/hyperi-io/hyperi-ci/commit/ba92aeec3c33d0c290cc689f87664423704c8023)), closes [#610](https://github.com/hyperi-io/hyperi-ci/issues/610)
* **deps:** report when a pinned runtime falls behind upstream ([#614](https://github.com/hyperi-io/hyperi-ci/issues/614)) ([8718219](https://github.com/hyperi-io/hyperi-ci/commit/87182191d683e2c438e8a726fc5b7bf35ef2b3c5))

## [2.13.4](https://github.com/hyperi-io/hyperi-ci/compare/v2.13.3...v2.13.4) (2026-10-08)

### Bug Fixes

* **ci:** judge a rehearsal on the workflow it edited, not the first run ([#604](https://github.com/hyperi-io/hyperi-ci/issues/604)) ([c2e5a83](https://github.com/hyperi-io/hyperi-ci/commit/c2e5a83e5b002b3b1ffd19dd53e4bd515d8a3269))
* **ci:** wait only on rehearsed workflows that run on pull requests ([#605](https://github.com/hyperi-io/hyperi-ci/issues/605)) ([54091e8](https://github.com/hyperi-io/hyperi-ci/commit/54091e8f4f00f8aa5a06bd9c372997f92b09aa1f))
* **release:** assemble a thin chart from the deployment contract ([#602](https://github.com/hyperi-io/hyperi-ci/issues/602)) ([f193ebd](https://github.com/hyperi-io/hyperi-ci/commit/f193ebd03772802862f316a9717c4e5ed261fbc1))

## [2.13.3](https://github.com/hyperi-io/hyperi-ci/compare/v2.13.2...v2.13.3) (2026-10-08)

### Bug Fixes

* **ci:** refuse a rehearsal while the runner-image canary runs ([#594](https://github.com/hyperi-io/hyperi-ci/issues/594)) ([c718c7f](https://github.com/hyperi-io/hyperi-ci/commit/c718c7f6c1fb7bc50c40bf6a2e7e0d45bf8de1b6))
* **cli:** accept -C/--project-dir on lint-iac like every other verb ([#586](https://github.com/hyperi-io/hyperi-ci/issues/586)) ([96ba61d](https://github.com/hyperi-io/hyperi-ci/commit/96ba61dc861126e5e81fcdc6fbad47dca88e48fe))
* **quality:** let a value already set win over the compose check's placeholder ([#588](https://github.com/hyperi-io/hyperi-ci/issues/588)) ([99dc4b7](https://github.com/hyperi-io/hyperi-ci/commit/99dc4b713f138adee09145d2b52b2fca26992b34))
* **rust:** retry cargo deny when its advisory database will not load ([#584](https://github.com/hyperi-io/hyperi-ci/issues/584)) ([638a421](https://github.com/hyperi-io/hyperi-ci/commit/638a421767333c4515aff1d24dc890f4157eb86e))
* **typescript:** read package.json through one helper ([#590](https://github.com/hyperi-io/hyperi-ci/issues/590)) ([96066e8](https://github.com/hyperi-io/hyperi-ci/commit/96066e8737f6f04be87faea1978c1048f4d8d7e6))

## [2.13.2](https://github.com/hyperi-io/hyperi-ci/compare/v2.13.1...v2.13.2) (2026-10-08)

### Bug Fixes

* clear the rust and release code leftovers from the docstring sweep ([#582](https://github.com/hyperi-io/hyperi-ci/issues/582)) ([11fbc60](https://github.com/hyperi-io/hyperi-ci/commit/11fbc607a0632e7ddfef8f8d8ee1aa5d06dd2a84)), closes [#578](https://github.com/hyperi-io/hyperi-ci/issues/578)
* parse commented renovate.json5 and treat FROM --platform as a new stage ([#583](https://github.com/hyperi-io/hyperi-ci/issues/583)) ([006535b](https://github.com/hyperi-io/hyperi-ci/commit/006535bb2c94cbffbd990877a0b9b80d8ef76ce0)), closes [#581](https://github.com/hyperi-io/hyperi-ci/issues/581)
* **quality:** lint Helm renders with kube-linter and surface skipped targets ([#576](https://github.com/hyperi-io/hyperi-ci/issues/576)) ([d6fe354](https://github.com/hyperi-io/hyperi-ci/commit/d6fe354164455ed672bbf357961d366b904f16ab)), closes [#575](https://github.com/hyperi-io/hyperi-ci/issues/575)
* **rust:** match stale -sys rlibs by crate name; cut docstring padding in rust and release ([#577](https://github.com/hyperi-io/hyperi-ci/issues/577)) ([ca43f3d](https://github.com/hyperi-io/hyperi-ci/commit/ca43f3d20fd842b06efc7477d9be8191af0e5c53))

## [2.13.1](https://github.com/hyperi-io/hyperi-ci/compare/v2.13.0...v2.13.1) (2026-10-08)

### Bug Fixes

* **bootstrap:** bake the versions.yaml python runtime into the image ([#572](https://github.com/hyperi-io/hyperi-ci/issues/572)) ([9d6ff10](https://github.com/hyperi-io/hyperi-ci/commit/9d6ff1066e8e02596f9fac46008f7f8c63c62364))
* **container:** expose the pushed image digest as a step output ([#551](https://github.com/hyperi-io/hyperi-ci/issues/551)) ([97838b8](https://github.com/hyperi-io/hyperi-ci/commit/97838b8cc13a01da7fa4fb9c3c171c6c7870d9a1))
* **quality:** keep lint-iac's checkov scan off the working tree ([#574](https://github.com/hyperi-io/hyperi-ci/issues/574)) ([f0f8ba8](https://github.com/hyperi-io/hyperi-ci/commit/f0f8ba8d1e182fa0f94aa014503d73f9d9e0bb67))
* **quality:** run every language's gate tools through one runner ([#559](https://github.com/hyperi-io/hyperi-ci/issues/559)) ([df5795a](https://github.com/hyperi-io/hyperi-ci/commit/df5795a5bb5fbe5357786ea6b0ac16273a1056fe)), closes [#538](https://github.com/hyperi-io/hyperi-ci/issues/538)
* **release:** publish a library chart when release.helm.charts names it ([#573](https://github.com/hyperi-io/hyperi-ci/issues/573)) ([9b58e9c](https://github.com/hyperi-io/hyperi-ci/commit/9b58e9c155894f24f1eb2d4deb2b662733f3978f))
* **release:** publish Helm charts in the release tail before the tag ([#552](https://github.com/hyperi-io/hyperi-ci/issues/552)) ([0318650](https://github.com/hyperi-io/hyperi-ci/commit/0318650deb868a1e0e4505ef176de51cd168a4c7))
* **release:** read the R2 bucket, account and URL from org config ([#555](https://github.com/hyperi-io/hyperi-ci/issues/555)) ([a709ee3](https://github.com/hyperi-io/hyperi-ci/commit/a709ee3c489d3fd136e3b20a167e3fe4113e44ce))
* **rust:** keep the feature-matrix check from editing Cargo.toml ([#571](https://github.com/hyperi-io/hyperi-ci/issues/571)) ([e174ba0](https://github.com/hyperi-io/hyperi-ci/commit/e174ba06fca91472d50cf5306063383aad4bfc64))

## [2.13.0](https://github.com/hyperi-io/hyperi-ci/compare/v2.12.18...v2.13.0) (2026-10-08)

### Features

* **quality:** add lint-iac for charts, manifests, tofu, ansible and compose ([#549](https://github.com/hyperi-io/hyperi-ci/issues/549)) ([7132003](https://github.com/hyperi-io/hyperi-ci/commit/7132003175dea63b219e8975c8e67d02cf43570c))

### Bug Fixes

* **deps:** override smol-toml and katex past their advisories in the docs tools ([#541](https://github.com/hyperi-io/hyperi-ci/issues/541)) ([ba6c9c1](https://github.com/hyperi-io/hyperi-ci/commit/ba6c9c19dfc9df5042614632a482b086feca308d))
* **golang:** fail the gofmt gate when files need formatting ([#545](https://github.com/hyperi-io/hyperi-ci/issues/545)) ([2a564be](https://github.com/hyperi-io/hyperi-ci/commit/2a564beae59cfc8f50cfff1e5b45226f1344339d))
* **release:** keep every publish-charts table in the release notes ([#548](https://github.com/hyperi-io/hyperi-ci/issues/548)) ([3d53877](https://github.com/hyperi-io/hyperi-ci/commit/3d538776b1c80aac9d11d6c647cda45ff3efbe96))
* **release:** publish committed Helm charts to an OCI registry ([#543](https://github.com/hyperi-io/hyperi-ci/issues/543)) ([f2c292e](https://github.com/hyperi-io/hyperi-ci/commit/f2c292e17e32febe1751f387e6a8b2f3715feeb6))
* **rust:** fail a blocking cargo audit that never loads its advisory DB ([#544](https://github.com/hyperi-io/hyperi-ci/issues/544)) ([d031cde](https://github.com/hyperi-io/hyperi-ci/commit/d031cdecfdb6a706f1f66ccde0917323eb762d49))

## [2.12.18](https://github.com/hyperi-io/hyperi-ci/compare/v2.12.17...v2.12.18) (2026-10-07)

### Bug Fixes

* **bootstrap:** drop the unpinned binstall bake, pin sccache, bake one Node ([#536](https://github.com/hyperi-io/hyperi-ci/issues/536)) ([664a5d5](https://github.com/hyperi-io/hyperi-ci/commit/664a5d511296f1bd7d3b56d0cba0c6e1aecc40a3)), closes [#535](https://github.com/hyperi-io/hyperi-ci/issues/535)
* **rust:** stop installing the distro's unversioned clang ([#534](https://github.com/hyperi-io/hyperi-ci/issues/534)) ([9117d30](https://github.com/hyperi-io/hyperi-ci/commit/9117d303e1b0951fa4f57a42d86f483d7105cf43)), closes [#533](https://github.com/hyperi-io/hyperi-ci/issues/533)

## [2.12.17](https://github.com/hyperi-io/hyperi-ci/compare/v2.12.16...v2.12.17) (2026-10-06)

### Bug Fixes

* **rust:** bake and use only the designated LLVM version ([#529](https://github.com/hyperi-io/hyperi-ci/issues/529)) ([7079e6c](https://github.com/hyperi-io/hyperi-ci/commit/7079e6c0072f0120bb91a0aaac9dd12c0a2255ff)), closes [#519](https://github.com/hyperi-io/hyperi-ci/issues/519)

## [2.12.16](https://github.com/hyperi-io/hyperi-ci/compare/v2.12.15...v2.12.16) (2026-10-06)

### Bug Fixes

* **rust:** scope PGO and BOLT builds to the shipped binary ([#527](https://github.com/hyperi-io/hyperi-ci/issues/527)) ([481cd4a](https://github.com/hyperi-io/hyperi-ci/commit/481cd4a6b0dae0d5a422c79fdf4cc9f902f1e4fe)), closes [#526](https://github.com/hyperi-io/hyperi-ci/issues/526)

## [2.12.15](https://github.com/hyperi-io/hyperi-ci/compare/v2.12.14...v2.12.15) (2026-10-06)

### Bug Fixes

* **python:** remove the Nuitka build strategy ([#525](https://github.com/hyperi-io/hyperi-ci/issues/525)) ([e33809a](https://github.com/hyperi-io/hyperi-ci/commit/e33809a23fb398ff2d6c0fbae9bea7e912eb61aa))

## [2.12.14](https://github.com/hyperi-io/hyperi-ci/compare/v2.12.13...v2.12.14) (2026-10-06)

### Bug Fixes

* **rust:** link and BOLT with the designated LLVM version ([#520](https://github.com/hyperi-io/hyperi-ci/issues/520)) ([832f091](https://github.com/hyperi-io/hyperi-ci/commit/832f091385da64b18e635c835081dd6531396c36)), closes [#519](https://github.com/hyperi-io/hyperi-ci/issues/519)

## [2.12.13](https://github.com/hyperi-io/hyperi-ci/compare/v2.12.12...v2.12.13) (2026-10-05)

### Bug Fixes

* **rust:** install the requested toolchain on ARC runners too ([#510](https://github.com/hyperi-io/hyperi-ci/issues/510)) ([cbdd4b4](https://github.com/hyperi-io/hyperi-ci/commit/cbdd4b42d5ab1f123b7930b10c17d62301a60051)), closes [#509](https://github.com/hyperi-io/hyperi-ci/issues/509)

## [2.12.12](https://github.com/hyperi-io/hyperi-ci/compare/v2.12.11...v2.12.12) (2026-10-03)

### Bug Fixes

* **ci:** stop the Gate job warning about an empty workdir ([#512](https://github.com/hyperi-io/hyperi-ci/issues/512)) ([f7eef4d](https://github.com/hyperi-io/hyperi-ci/commit/f7eef4d8545d62a9981f52aa32e134ecf1efdcf3))
* **python:** keep a capped tool's last line, its own count ([#513](https://github.com/hyperi-io/hyperi-ci/issues/513)) ([5214371](https://github.com/hyperi-io/hyperi-ci/commit/5214371fde6a5fbe5a1f6c2262eff9e2a4eb8178))

## [2.12.11](https://github.com/hyperi-io/hyperi-ci/compare/v2.12.10...v2.12.11) (2026-10-03)

### Bug Fixes

* **python:** count warn-tier overflow as lines ([#511](https://github.com/hyperi-io/hyperi-ci/issues/511)) ([ebce38a](https://github.com/hyperi-io/hyperi-ci/commit/ebce38a7ebf740bdc51b145046e109446b6a2c12))

## [2.12.10](https://github.com/hyperi-io/hyperi-ci/compare/v2.12.9...v2.12.10) (2026-10-03)

### Bug Fixes

* **go:** let the govulncheck install fetch the Go toolchain it needs ([#506](https://github.com/hyperi-io/hyperi-ci/issues/506)) ([ab4ab90](https://github.com/hyperi-io/hyperi-ci/commit/ab4ab9048cd23725f0c8128644a8fc4649fa64be)), closes [#501](https://github.com/hyperi-io/hyperi-ci/issues/501)
* **rust:** install native deps with the workflow's hyperi-ci, not the release ([#508](https://github.com/hyperi-io/hyperi-ci/issues/508)) ([c39ee0a](https://github.com/hyperi-io/hyperi-ci/commit/c39ee0a2d2efffdb9b68e15dc221cccbebd0fa58)), closes [#501](https://github.com/hyperi-io/hyperi-ci/issues/501)
* **rust:** install the dev packages rdkafka.pc requires ([#507](https://github.com/hyperi-io/hyperi-ci/issues/507)) ([0c9af68](https://github.com/hyperi-io/hyperi-ci/commit/0c9af6831ce42f98b9205d12c41939d3193c86ab)), closes [#501](https://github.com/hyperi-io/hyperi-ci/issues/501)

## [2.12.9](https://github.com/hyperi-io/hyperi-ci/compare/v2.12.8...v2.12.9) (2026-10-03)

### Bug Fixes

* **charset:** clear banned typography across src, scripts and .github ([#502](https://github.com/hyperi-io/hyperi-ci/issues/502)) ([8547dbb](https://github.com/hyperi-io/hyperi-ci/commit/8547dbb56eb8adb125042643123d55ab7a0e6154)), closes [#169](https://github.com/hyperi-io/hyperi-ci/issues/169)
* **ci:** install the real-binary test tools in hyperi-ci's own Test job ([#504](https://github.com/hyperi-io/hyperi-ci/issues/504)) ([1cf72b6](https://github.com/hyperi-io/hyperi-ci/commit/1cf72b6fc4a782501fd007567def746eab2bd581))
* **python:** resolve ruff security and semgrep findings in hyperi-ci's own code ([#497](https://github.com/hyperi-io/hyperi-ci/issues/497)) ([ec85f17](https://github.com/hyperi-io/hyperi-ci/commit/ec85f17c0518ff3f28ec23bbe9cbf6023d2d2aae))
* **python:** resolve ty findings in pytest_args and test_tool_pins ([#495](https://github.com/hyperi-io/hyperi-ci/issues/495)) ([7f20e6e](https://github.com/hyperi-io/hyperi-ci/commit/7f20e6eb999d3ec608e694f8a97c56cf6a295f06))
* **tests:** stop negative-case test ids annotating the CI run ([#496](https://github.com/hyperi-io/hyperi-ci/issues/496)) ([925f395](https://github.com/hyperi-io/hyperi-ci/commit/925f3956aee2dca6fd459df8681dccca0829edfe))
* **tests:** stop test fixtures annotating the CI run ([#493](https://github.com/hyperi-io/hyperi-ci/issues/493)) ([84e3f39](https://github.com/hyperi-io/hyperi-ci/commit/84e3f397dc37eeb458675e9fe33751ec51c18c35))

## [2.12.8](https://github.com/hyperi-io/hyperi-ci/compare/v2.12.7...v2.12.8) (2026-10-02)

### Bug Fixes

* **container:** nest buildx builder in pod cgroup ([#488](https://github.com/hyperi-io/hyperi-ci/issues/488)) ([ab65ef7](https://github.com/hyperi-io/hyperi-ci/commit/ab65ef721a920aed91b96eac141d0efa73a6cdb6)), closes [#284](https://github.com/hyperi-io/hyperi-ci/issues/284)
* **python:** run bandit and vulture on the project's Python ([#492](https://github.com/hyperi-io/hyperi-ci/issues/492)) ([88461b8](https://github.com/hyperi-io/hyperi-ci/commit/88461b8a4ced99b9cca78d0112052883f34ac387))
* **quality:** check semgrep's compatibility-rule table against the registry weekly ([#487](https://github.com/hyperi-io/hyperi-ci/issues/487)) ([d6bd6af](https://github.com/hyperi-io/hyperi-ci/commit/d6bd6af8f2c42dfa191dbadcc813e87530b177c2)), closes [#486](https://github.com/hyperi-io/hyperi-ci/issues/486)

## [2.12.7](https://github.com/hyperi-io/hyperi-ci/compare/v2.12.6...v2.12.7) (2026-10-02)

### Bug Fixes

* **ci:** pass the dispatch tag through hyperi-ci's own workflow ([#481](https://github.com/hyperi-io/hyperi-ci/issues/481)) ([ea8ff90](https://github.com/hyperi-io/hyperi-ci/commit/ea8ff90d529154b6f40528fa4c73d9c2b8ab065f)), closes [#478](https://github.com/hyperi-io/hyperi-ci/issues/478)
* **ci:** run Quality and Test on merge queue entries ([#469](https://github.com/hyperi-io/hyperi-ci/issues/469)) ([8787066](https://github.com/hyperi-io/hyperi-ci/commit/8787066cbb4d9e9ea47fc284b90263ccc7a25d20)), closes [#468](https://github.com/hyperi-io/hyperi-ci/issues/468)
* **ci:** run the commit check on merge queue entries ([#466](https://github.com/hyperi-io/hyperi-ci/issues/466)) ([379c1d9](https://github.com/hyperi-io/hyperi-ci/commit/379c1d91b7f29d97c03493a6006c93467eb3e8c5)), closes [#422](https://github.com/hyperi-io/hyperi-ci/issues/422) [#468](https://github.com/hyperi-io/hyperi-ci/issues/468)
* **ci:** skip option values and fail on a broken CLI dump in the interface gate ([#476](https://github.com/hyperi-io/hyperi-ci/issues/476)) ([7ecf890](https://github.com/hyperi-io/hyperi-ci/commit/7ecf890c6c3c6a0a6360c59fd0c7b2464af8b16d)), closes [#463](https://github.com/hyperi-io/hyperi-ci/issues/463) [#474](https://github.com/hyperi-io/hyperi-ci/issues/474) [#474](https://github.com/hyperi-io/hyperi-ci/issues/474)
* **common:** end stream_cmd's drain on a failed read ([#473](https://github.com/hyperi-io/hyperi-ci/issues/473)) ([8539d1e](https://github.com/hyperi-io/hyperi-ci/commit/8539d1ed98e103d04bf7f32b43847b9e075efe43)), closes [#460](https://github.com/hyperi-io/hyperi-ci/issues/460) [#426](https://github.com/hyperi-io/hyperi-ci/issues/426)
* **python:** apply quality.ignore ruff entries to the docstring pass ([#477](https://github.com/hyperi-io/hyperi-ci/issues/477)) ([7a5aff9](https://github.com/hyperi-io/hyperi-ci/commit/7a5aff90d2885db60e8121170470d26478c0aef4))
* **python:** keep only failed tests' tmp dirs ([#485](https://github.com/hyperi-io/hyperi-ci/issues/485)) ([63ae9cf](https://github.com/hyperi-io/hyperi-ci/commit/63ae9cf403b2d5d1c79df452723ba37acef6dce5)), closes [#484](https://github.com/hyperi-io/hyperi-ci/issues/484)
* **quality:** skip semgrep's Python compatibility rules below the project's floor ([#483](https://github.com/hyperi-io/hyperi-ci/issues/483)) ([0148357](https://github.com/hyperi-io/hyperi-ci/commit/014835767af2b2c3a7efdf832049d6744211b38b)), closes [#482](https://github.com/hyperi-io/hyperi-ci/issues/482)
* **release:** build the container image for a push-triggered prerelease ([#480](https://github.com/hyperi-io/hyperi-ci/issues/480)) ([33b5272](https://github.com/hyperi-io/hyperi-ci/commit/33b527223c877c0dd158959bb9004e225cdc8c46)), closes [#479](https://github.com/hyperi-io/hyperi-ci/issues/479)
* **release:** commit a beta release back to beta, not main ([#470](https://github.com/hyperi-io/hyperi-ci/issues/470)) ([2ba15ab](https://github.com/hyperi-io/hyperi-ci/commit/2ba15ab5a56f29aa827a1daae7251b13331640e0)), closes [#417](https://github.com/hyperi-io/hyperi-ci/issues/417)
* **release:** publish a from-head dispatch only from a release branch ([#472](https://github.com/hyperi-io/hyperi-ci/issues/472)) ([3af9e0f](https://github.com/hyperi-io/hyperi-ci/commit/3af9e0f2a96a312d29e88068da1c3cd826af9058)), closes [#471](https://github.com/hyperi-io/hyperi-ci/issues/471)

## [2.12.6](https://github.com/hyperi-io/hyperi-ci/compare/v2.12.5...v2.12.6) (2026-10-01)

### Bug Fixes

* **ci:** back off between composite download retries ([#464](https://github.com/hyperi-io/hyperi-ci/issues/464)) ([f9a4c81](https://github.com/hyperi-io/hyperi-ci/commit/f9a4c81983c54e2f9c2ae1424b7742249fbe0522))
* **ci:** check workflow options against the published CLI ([#463](https://github.com/hyperi-io/hyperi-ci/issues/463)) ([71e889c](https://github.com/hyperi-io/hyperi-ci/commit/71e889c9ecbd3302f2f71f88b5a09043355b89bb)), closes [#443](https://github.com/hyperi-io/hyperi-ci/issues/443)
* **common:** stop stream_cmd's reader reading a reused fd ([#461](https://github.com/hyperi-io/hyperi-ci/issues/461)) ([b7ae700](https://github.com/hyperi-io/hyperi-ci/commit/b7ae700255d25759c6c6fa12f95e031aa401951d)), closes [#460](https://github.com/hyperi-io/hyperi-ci/issues/460)
* **deps:** catch up drifted tool pins ([#454](https://github.com/hyperi-io/hyperi-ci/issues/454)) ([e404f2d](https://github.com/hyperi-io/hyperi-ci/commit/e404f2d7d8104e924141c4569058fe143a837f02)), closes [#68](https://github.com/hyperi-io/hyperi-ci/issues/68) [#155](https://github.com/hyperi-io/hyperi-ci/issues/155)
* **python:** pass bandit one --exclude list ([#458](https://github.com/hyperi-io/hyperi-ci/issues/458)) ([b8a03f0](https://github.com/hyperi-io/hyperi-ci/commit/b8a03f04e1a3895d6a8d654060c01f9615b5579c)), closes [#439](https://github.com/hyperi-io/hyperi-ci/issues/439)
* **python:** run the pinned quality tool even when another version is on PATH ([#451](https://github.com/hyperi-io/hyperi-ci/issues/451)) ([9f7d305](https://github.com/hyperi-io/hyperi-ci/commit/9f7d30549b62032abf8dce4c112fb38c83c4edd3))
* **quality:** let a doc-paths marker accept one known reference ([#462](https://github.com/hyperi-io/hyperi-ci/issues/462)) ([a254935](https://github.com/hyperi-io/hyperi-ci/commit/a254935c0f0764ed5b3e178e8353c0a36d1aa89e))
* **quality:** run pinned semgrep and cargo-hack, warn on local tool version drift ([#453](https://github.com/hyperi-io/hyperi-ci/issues/453)) ([9ec43d6](https://github.com/hyperi-io/hyperi-ci/commit/9ec43d6c05749806a5b7a887da624f7142fbb202)), closes [#452](https://github.com/hyperi-io/hyperi-ci/issues/452) [#451](https://github.com/hyperi-io/hyperi-ci/issues/451) [#452](https://github.com/hyperi-io/hyperi-ci/issues/452)
* **release:** pass the caller's runner-mode to the release-tail jobs ([#465](https://github.com/hyperi-io/hyperi-ci/issues/465)) ([067e84a](https://github.com/hyperi-io/hyperi-ci/commit/067e84a90717c30ef2e18e5243953f3f4268c5a7)), closes [#442](https://github.com/hyperi-io/hyperi-ci/issues/442)
* **release:** stop setup-uv warning on the pre-checkout install ([#457](https://github.com/hyperi-io/hyperi-ci/issues/457)) ([7c69fe1](https://github.com/hyperi-io/hyperi-ci/commit/7c69fe19c94b69d7170ababfebdcc57ef09a50b3)), closes [actions/download-artifact#484](https://github.com/actions/download-artifact/issues/484)
* **rust:** report HTML coverage for every workspace member ([#467](https://github.com/hyperi-io/hyperi-ci/issues/467)) ([1494e82](https://github.com/hyperi-io/hyperi-ci/commit/1494e822efd2216b19eed8e6be1616cfeee074f8)), closes [#432](https://github.com/hyperi-io/hyperi-ci/issues/432)
* **rust:** report unstripped binaries, use run_cmd ([#459](https://github.com/hyperi-io/hyperi-ci/issues/459)) ([7294d7b](https://github.com/hyperi-io/hyperi-ci/commit/7294d7b676b63a809ac93fc59714d96ead365ffb)), closes [#444](https://github.com/hyperi-io/hyperi-ci/issues/444)

## [2.12.5](https://github.com/hyperi-io/hyperi-ci/compare/v2.12.4...v2.12.5) (2026-10-01)

### Bug Fixes

* **container:** keep repo-named paths and the version inside the checkout ([#448](https://github.com/hyperi-io/hyperi-ci/issues/448)) ([ddd3ecd](https://github.com/hyperi-io/hyperi-ci/commit/ddd3ecd975631d6ebd63b086b768428400b688cc))
* **deps:** relock node-tools to take dompurify 3.4.16 ([#445](https://github.com/hyperi-io/hyperi-ci/issues/445)) ([5532eea](https://github.com/hyperi-io/hyperi-ci/commit/5532eeac92c80aed4a755f13d9e088825e812f98))
* **python:** detect source directories instead of assuming src/ ([#446](https://github.com/hyperi-io/hyperi-ci/issues/446)) ([6a0223f](https://github.com/hyperi-io/hyperi-ci/commit/6a0223fbc38832d268757f097d6cad9508aa8379))
* **release:** run no repo code in the Container job ([#447](https://github.com/hyperi-io/hyperi-ci/issues/447)) ([71a60a1](https://github.com/hyperi-io/hyperi-ci/commit/71a60a13a7d4e5d67849864c7f82d6d7af72e3b1)), closes [dfe-engine#271](https://github.com/hyperi-io/dfe-engine/issues/271) [#402](https://github.com/hyperi-io/hyperi-ci/issues/402)
* **rust:** share one cargo profile across PGO+BOLT ([#449](https://github.com/hyperi-io/hyperi-ci/issues/449)) ([816d159](https://github.com/hyperi-io/hyperi-ci/commit/816d159a0227f32c7047750630bd0d7d9ae26bbc)), closes [#444](https://github.com/hyperi-io/hyperi-ci/issues/444)

## [2.12.4](https://github.com/hyperi-io/hyperi-ci/compare/v2.12.3...v2.12.4) (2026-09-30)

### Bug Fixes

* **deps:** say why cargo enrichment gave up, and stop the no-lock test flaking ([#435](https://github.com/hyperi-io/hyperi-ci/issues/435)) ([b7f60a4](https://github.com/hyperi-io/hyperi-ci/commit/b7f60a4419ca395f3524b63f0163f35dec6669af))
* **rust:** build profile-use steps without sccache, and take the BOLT profile on the PGO layout ([#438](https://github.com/hyperi-io/hyperi-ci/issues/438)) ([bbeb2b0](https://github.com/hyperi-io/hyperi-ci/commit/bbeb2b0eb166a2c84f0a06705f18708852acc326)), closes [#436](https://github.com/hyperi-io/hyperi-ci/issues/436) [#437](https://github.com/hyperi-io/hyperi-ci/issues/437)

## [2.12.3](https://github.com/hyperi-io/hyperi-ci/compare/v2.12.2...v2.12.3) (2026-09-30)

### Bug Fixes

* **release:** close the v2.12.2 review findings ([#434](https://github.com/hyperi-io/hyperi-ci/issues/434)) ([c247e88](https://github.com/hyperi-io/hyperi-ci/commit/c247e88677212e501f90482310d180671d571bbd)), closes [#N](https://github.com/hyperi-io/hyperi-ci/issues/N)

## [2.12.2](https://github.com/hyperi-io/hyperi-ci/compare/v2.12.1...v2.12.2) (2026-09-30)

### Bug Fixes

* **ci:** let a caller raise the Build job's timeout ([#429](https://github.com/hyperi-io/hyperi-ci/issues/429)) ([37e0ab2](https://github.com/hyperi-io/hyperi-ci/commit/37e0ab27d2f045bbbdae2ef249c3e35ff979d8a4)), closes [#394](https://github.com/hyperi-io/hyperi-ci/issues/394) [#262](https://github.com/hyperi-io/hyperi-ci/issues/262)
* **quality:** validate the PR title as the squash-merge subject ([#421](https://github.com/hyperi-io/hyperi-ci/issues/421)) ([ed067e9](https://github.com/hyperi-io/hyperi-ci/commit/ed067e9453fed89046b0f108ca6aa5f50d031406)), closes [#207](https://github.com/hyperi-io/hyperi-ci/issues/207)
* **release:** open an issue when the release commit-back fails ([#433](https://github.com/hyperi-io/hyperi-ci/issues/433)) ([94398ee](https://github.com/hyperi-io/hyperi-ci/commit/94398ee1af59d3ffff158b8550094c05eb445bf2))
* **release:** publish prepared artefacts from a job that runs no repo code ([#416](https://github.com/hyperi-io/hyperi-ci/issues/416)) ([2041679](https://github.com/hyperi-io/hyperi-ci/commit/20416797568073e1402f1ae7db2c358cbd4608d2)), closes [#409](https://github.com/hyperi-io/hyperi-ci/issues/409) [#413](https://github.com/hyperi-io/hyperi-ci/issues/413) [#409](https://github.com/hyperi-io/hyperi-ci/issues/409)

## [2.12.1](https://github.com/hyperi-io/hyperi-ci/compare/v2.12.0...v2.12.1) (2026-09-29)

### Bug Fixes

* **rust:** cap cargo jobs by the runner's memory limit ([#427](https://github.com/hyperi-io/hyperi-ci/issues/427)) ([0854924](https://github.com/hyperi-io/hyperi-ci/commit/0854924115cfdc9c83aa754ea577265bba7697d6))
* **rust:** restore the manifests cargo-hack rewrites in the feature matrix ([#424](https://github.com/hyperi-io/hyperi-ci/issues/424)) ([1c7f5b0](https://github.com/hyperi-io/hyperi-ci/commit/1c7f5b0e230c776b8fd56f968f5951093026e37f))
* **rust:** route quality tool output through the logger and correct the feature-matrix docs ([#425](https://github.com/hyperi-io/hyperi-ci/issues/425)) ([89b04bf](https://github.com/hyperi-io/hyperi-ci/commit/89b04bfd8bbfd1571285266f4d89c8c6ec121147))

## [2.12.0](https://github.com/hyperi-io/hyperi-ci/compare/v2.11.8...v2.12.0) (2026-09-29)

### Features

* **test:** let a project opt into native tools such as helm for its tests ([e9291b5](https://github.com/hyperi-io/hyperi-ci/commit/e9291b565a07db0546d560e4caea08f6c800e1f9)), closes [#410](https://github.com/hyperi-io/hyperi-ci/issues/410)

### Bug Fixes

* **quality:** skip COMMERCIAL.md and AI-TRAINING-POLICY.md in the doc lints ([#420](https://github.com/hyperi-io/hyperi-ci/issues/420)) ([4d79a40](https://github.com/hyperi-io/hyperi-ci/commit/4d79a406b3e24e815784527ed527531e940e9a72)), closes [#210](https://github.com/hyperi-io/hyperi-ci/issues/210)
* **release:** report a refused release commit instead of retrying it as a race ([#423](https://github.com/hyperi-io/hyperi-ci/issues/423)) ([3df01be](https://github.com/hyperi-io/hyperi-ci/commit/3df01be09a2bc3574d4468a758e704270cb16b25))
* **release:** run a release's repo code apart from its upload credentials ([7e017ca](https://github.com/hyperi-io/hyperi-ci/commit/7e017ca00c751cd6a1dac2b36663970a58b7a93a)), closes [#409](https://github.com/hyperi-io/hyperi-ci/issues/409)
* **rust:** link aarch64 BOLT without the A53 fix ([#419](https://github.com/hyperi-io/hyperi-ci/issues/419)) ([bca92f2](https://github.com/hyperi-io/hyperi-ci/commit/bca92f20fed889a9e899af97fdd3a2142ccff8d5)), closes [#262](https://github.com/hyperi-io/hyperi-ci/issues/262)

## [2.11.8](https://github.com/hyperi-io/hyperi-ci/compare/v2.11.7...v2.11.8) (2026-09-29)

### Bug Fixes

* **ci:** keep Docker Hub credentials off disk while repo code runs ([#411](https://github.com/hyperi-io/hyperi-ci/issues/411)) ([7cd72a4](https://github.com/hyperi-io/hyperi-ci/commit/7cd72a4b7e4e68b3231e7792e2cb5ddca4e4f979)), closes [#406](https://github.com/hyperi-io/hyperi-ci/issues/406)
* **ci:** keep the job token out of sibling clones' git config ([#404](https://github.com/hyperi-io/hyperi-ci/issues/404)) ([6631c6e](https://github.com/hyperi-io/hyperi-ci/commit/6631c6ee671c1959aa2ab36b7de50b3462b1387b)), closes [#398](https://github.com/hyperi-io/hyperi-ci/issues/398)
* **ci:** read the fleet sweep's verdict from the run's own conclusion ([#407](https://github.com/hyperi-io/hyperi-ci/issues/407)) ([5e23c1b](https://github.com/hyperi-io/hyperi-ci/commit/5e23c1b599fdb7fa8c88beb973a17059789582e4)), closes [#401](https://github.com/hyperi-io/hyperi-ci/issues/401)
* **ci:** stop the Test job's checkout leaving the job token where tests can read it ([#405](https://github.com/hyperi-io/hyperi-ci/issues/405)) ([1d2dbc0](https://github.com/hyperi-io/hyperi-ci/commit/1d2dbc09bde9cbcc8dbe29f87d2e48eb567264db)), closes [#402](https://github.com/hyperi-io/hyperi-ci/issues/402)
* **deps:** pin lodash-es past its prototype-pollution and template-injection advisories ([#399](https://github.com/hyperi-io/hyperi-ci/issues/399)) ([e916898](https://github.com/hyperi-io/hyperi-ci/commit/e9168982d5eb4b3b189718fd856a04af7d0de867))

## [2.11.7](https://github.com/hyperi-io/hyperi-ci/compare/v2.11.6...v2.11.7) (2026-09-29)

### Bug Fixes

* **ci:** let a caller give its tests a GitHub token and a Test timeout ([#394](https://github.com/hyperi-io/hyperi-ci/issues/394)) ([13ee5c5](https://github.com/hyperi-io/hyperi-ci/commit/13ee5c5fd54b6497aeaa55b179449689fd6f046f)), closes [#300](https://github.com/hyperi-io/hyperi-ci/issues/300) [#262](https://github.com/hyperi-io/hyperi-ci/issues/262)
* **ci:** re-publish a tag dispatch under the tag's own version ([#396](https://github.com/hyperi-io/hyperi-ci/issues/396)) ([b07129d](https://github.com/hyperi-io/hyperi-ci/commit/b07129d0351e5a2594f103769e548a7e073d50d8)), closes [#105](https://github.com/hyperi-io/hyperi-ci/issues/105) [#364](https://github.com/hyperi-io/hyperi-ci/issues/364) [#352](https://github.com/hyperi-io/hyperi-ci/issues/352)
* **ci:** read project config on any runner and run Plan on the GH_RUNNER chain ([#400](https://github.com/hyperi-io/hyperi-ci/issues/400)) ([789594d](https://github.com/hyperi-io/hyperi-ci/commit/789594d85f3d9dc9a9e82f86d7229cb973f5349a)), closes [#291](https://github.com/hyperi-io/hyperi-ci/issues/291)
* **ci:** run Gate and Commit messages on the GH_RUNNER chain ([#382](https://github.com/hyperi-io/hyperi-ci/issues/382)) ([2bb6a9b](https://github.com/hyperi-io/hyperi-ci/commit/2bb6a9b83633c37a71e5c077f42efa05ac0ba31d)), closes [#291](https://github.com/hyperi-io/hyperi-ci/issues/291)
* **ci:** run hyperi-ci's own checks on the merge_group event ([#389](https://github.com/hyperi-io/hyperi-ci/issues/389)) ([e912551](https://github.com/hyperi-io/hyperi-ci/commit/e912551ff6986bf3caabc88f8e3aa3c3d75cc1ed)), closes [#228](https://github.com/hyperi-io/hyperi-ci/issues/228)
* **container:** ship the licence text and index annotations ([#381](https://github.com/hyperi-io/hyperi-ci/issues/381)) ([d57637e](https://github.com/hyperi-io/hyperi-ci/commit/d57637e30c05a2da2923cad8cf6c5f5c3959ee05)), closes [#345](https://github.com/hyperi-io/hyperi-ci/issues/345) [#346](https://github.com/hyperi-io/hyperi-ci/issues/346)
* **python:** stamp a hatch dynamic version file so the wheel carries the release ([#392](https://github.com/hyperi-io/hyperi-ci/issues/392)) ([e4e07a0](https://github.com/hyperi-io/hyperi-ci/commit/e4e07a024ee0303432d863922bd769e89989335b)), closes [#386](https://github.com/hyperi-io/hyperi-ci/issues/386)
* **quality:** install and run lychee, markdownlint-cli2 and the mermaid grammar check ([#388](https://github.com/hyperi-io/hyperi-ci/issues/388)) ([109b229](https://github.com/hyperi-io/hyperi-ci/commit/109b2298a67fc772a383412474992aa158d23f45)), closes [#226](https://github.com/hyperi-io/hyperi-ci/issues/226) [#230](https://github.com/hyperi-io/hyperi-ci/issues/230) [#230](https://github.com/hyperi-io/hyperi-ci/issues/230)
* **quality:** keep a repo's own osv-scanner.toml when hyperi-ci adds ignores ([#383](https://github.com/hyperi-io/hyperi-ci/issues/383)) ([fb7ae25](https://github.com/hyperi-io/hyperi-ci/commit/fb7ae25733ce857dd478d1ecfb552d14054771d7)), closes [#223](https://github.com/hyperi-io/hyperi-ci/issues/223)
* **quality:** let a repo name the directories whose paths are prescriptive ([#380](https://github.com/hyperi-io/hyperi-ci/issues/380)) ([aab5ed1](https://github.com/hyperi-io/hyperi-ci/commit/aab5ed10679f276533edacd08e397f2ec0a67682)), closes [#253](https://github.com/hyperi-io/hyperi-ci/issues/253)
* **quality:** report osv-scanner's unreachable-API exit as not scanned ([#397](https://github.com/hyperi-io/hyperi-ci/issues/397)) ([666d34e](https://github.com/hyperi-io/hyperi-ci/commit/666d34e159eae3581efa6da49e7e68cd4df0f7d9)), closes [#384](https://github.com/hyperi-io/hyperi-ci/issues/384)
* **quality:** run ruff's bandit rules as their own warn-tier pass ([#393](https://github.com/hyperi-io/hyperi-ci/issues/393)) ([945578c](https://github.com/hyperi-io/hyperi-ci/commit/945578c146a1186c5ecd5613143aa378b2c7c7b5)), closes [#347](https://github.com/hyperi-io/hyperi-ci/issues/347)
* **rust:** let a validate-only dispatch override the BOLT optimise flags ([#395](https://github.com/hyperi-io/hyperi-ci/issues/395)) ([8cc152a](https://github.com/hyperi-io/hyperi-ci/commit/8cc152a6f53f46ad17bb22d8004780c67303ec02)), closes [#262](https://github.com/hyperi-io/hyperi-ci/issues/262)
* **rust:** lint each feature set with clippy in the feature matrix ([#379](https://github.com/hyperi-io/hyperi-ci/issues/379)) ([0c86ea4](https://github.com/hyperi-io/hyperi-ci/commit/0c86ea4e70a89face1ce1c345bda36118f950625)), closes [#239](https://github.com/hyperi-io/hyperi-ci/issues/239) [#240](https://github.com/hyperi-io/hyperi-ci/issues/240) [#241](https://github.com/hyperi-io/hyperi-ci/issues/241) [#375](https://github.com/hyperi-io/hyperi-ci/issues/375)

## [2.11.6](https://github.com/hyperi-io/hyperi-ci/compare/v2.11.5...v2.11.6) (2026-09-28)

### Bug Fixes

* **ci:** refuse a rehearsal as proof of a composite change ([#374](https://github.com/hyperi-io/hyperi-ci/issues/374)) ([835f2c2](https://github.com/hyperi-io/hyperi-ci/commit/835f2c27435f366069a5553070427f9bff0588de)), closes [#355](https://github.com/hyperi-io/hyperi-ci/issues/355) [#366](https://github.com/hyperi-io/hyperi-ci/issues/366)
* **rust:** run llvm-cov coverage without sccache ([#377](https://github.com/hyperi-io/hyperi-ci/issues/377)) ([158d0da](https://github.com/hyperi-io/hyperi-ci/commit/158d0da42c7605529df3ce562d93d04a1ff70329)), closes [#361](https://github.com/hyperi-io/hyperi-ci/issues/361) [#376](https://github.com/hyperi-io/hyperi-ci/issues/376)

## [2.11.5](https://github.com/hyperi-io/hyperi-ci/compare/v2.11.4...v2.11.5) (2026-09-28)

### Bug Fixes

* **deployment:** resolve Dockerfile anchors in the final stage ([#373](https://github.com/hyperi-io/hyperi-ci/issues/373)) ([26c38e9](https://github.com/hyperi-io/hyperi-ci/commit/26c38e9c5b7e381981cf03df8d0c39f08bd974ed)), closes [#371](https://github.com/hyperi-io/hyperi-ci/issues/371)

## [2.11.4](https://github.com/hyperi-io/hyperi-ci/compare/v2.11.3...v2.11.4) (2026-09-28)

### Bug Fixes

* **ci:** stamp the version in Build with stamp-version ([#372](https://github.com/hyperi-io/hyperi-ci/issues/372)) ([ac5bc25](https://github.com/hyperi-io/hyperi-ci/commit/ac5bc25670307fe8ea66620e11688bd49cd8e379)), closes [#348](https://github.com/hyperi-io/hyperi-ci/issues/348)

## [2.11.3](https://github.com/hyperi-io/hyperi-ci/compare/v2.11.2...v2.11.3) (2026-09-28)

### Bug Fixes

* **deployment:** anchor Dockerfile overlays on whole instructions ([#370](https://github.com/hyperi-io/hyperi-ci/issues/370)) ([476c37d](https://github.com/hyperi-io/hyperi-ci/commit/476c37dac4f3ba488253a51079ab5b964bf997ff)), closes [#368](https://github.com/hyperi-io/hyperi-ci/issues/368) [#369](https://github.com/hyperi-io/hyperi-ci/issues/369)

## [2.11.2](https://github.com/hyperi-io/hyperi-ci/compare/v2.11.1...v2.11.2) (2026-09-28)

### Bug Fixes

* **container:** retry apt-get update through a mirror mid-sync ([#368](https://github.com/hyperi-io/hyperi-ci/issues/368)) ([1a8eb7e](https://github.com/hyperi-io/hyperi-ci/commit/1a8eb7edf5c394b8b6c06d59cd68e591be71e43c))
* **rust:** read cargo metadata through the shared helper ([#367](https://github.com/hyperi-io/hyperi-ci/issues/367)) ([f7b20e2](https://github.com/hyperi-io/hyperi-ci/commit/f7b20e28bba4ce536377c4f8ff006dcf0ef2484a))

## [2.11.1](https://github.com/hyperi-io/hyperi-ci/compare/v2.11.0...v2.11.1) (2026-09-28)

### Bug Fixes

* **ci:** run tests by tier, keep a schedule from publishing ([#355](https://github.com/hyperi-io/hyperi-ci/issues/355)) ([a238dc5](https://github.com/hyperi-io/hyperi-ci/commit/a238dc5aa441f1443c274fca1ca5b9235b451746))
* **quality:** keep the Cargo.lock nudge off Rust libraries ([#362](https://github.com/hyperi-io/hyperi-ci/issues/362)) ([ac116ec](https://github.com/hyperi-io/hyperi-ci/commit/ac116ec9547727515080210f53a7e13a8be3fc7f))
* **release:** never move main back to an older release ([#364](https://github.com/hyperi-io/hyperi-ci/issues/364)) ([5467ea5](https://github.com/hyperi-io/hyperi-ci/commit/5467ea588a7976d01b721c7c53a7543cca796f8e))
* **rust:** report feature sets that warn in the feature matrix ([#363](https://github.com/hyperi-io/hyperi-ci/issues/363)) ([89a4735](https://github.com/hyperi-io/hyperi-ci/commit/89a47357e5d819b41520a47c2b0d7839289b94ca)), closes [#333](https://github.com/hyperi-io/hyperi-ci/issues/333)
* **rust:** run llvm-cov incremental, and cover one feature set ([#361](https://github.com/hyperi-io/hyperi-ci/issues/361)) ([1ec691b](https://github.com/hyperi-io/hyperi-ci/commit/1ec691ba7db96f7492735e8f8fdfeadd476ed3c8))
* **rust:** test and lint every member of a root-package workspace ([#358](https://github.com/hyperi-io/hyperi-ci/issues/358)) ([67a5ee1](https://github.com/hyperi-io/hyperi-ci/commit/67a5ee1bc90ad68c256290206f9d2b75ce4ad90a)), closes [#334](https://github.com/hyperi-io/hyperi-ci/issues/334)
* **test:** guard rails for the full tier, skip reasons and JUnit in CI ([#360](https://github.com/hyperi-io/hyperi-ci/issues/360)) ([0b08c70](https://github.com/hyperi-io/hyperi-ci/commit/0b08c705f5ede330de18f61deee650b63b1d3db0)), closes [#344](https://github.com/hyperi-io/hyperi-ci/issues/344)
* **test:** patch run_cmd in the rust workspace coverage fixture ([#365](https://github.com/hyperi-io/hyperi-ci/issues/365)) ([aa4f8d4](https://github.com/hyperi-io/hyperi-ci/commit/aa4f8d42b0e03beb250122ca7f86c532626fb3ab)), closes [#361](https://github.com/hyperi-io/hyperi-ci/issues/361) [#358](https://github.com/hyperi-io/hyperi-ci/issues/358)
* **test:** worksteal with xdist, audit the last full test run ([#356](https://github.com/hyperi-io/hyperi-ci/issues/356)) ([b1c99cb](https://github.com/hyperi-io/hyperi-ci/commit/b1c99cb4e298d0538062b301db3c2b25d467fac2))

## [2.11.0](https://github.com/hyperi-io/hyperi-ci/compare/v2.10.13...v2.11.0) (2026-09-28)

### Features

* **release:** commit files a repo stamps with the version ([#351](https://github.com/hyperi-io/hyperi-ci/issues/351)) ([1f77e61](https://github.com/hyperi-io/hyperi-ci/commit/1f77e61ba167dc47aa2759769c6eb8c40b0646db))
* **test:** add a core/full test tier ([#353](https://github.com/hyperi-io/hyperi-ci/issues/353)) ([0364a29](https://github.com/hyperi-io/hyperi-ci/commit/0364a2993bd3a98f8a36d73ec231ec212f1ee13a))

### Bug Fixes

* **ci:** pass gate-audit dispatch inputs to the step through env ([#328](https://github.com/hyperi-io/hyperi-ci/issues/328)) ([82211da](https://github.com/hyperi-io/hyperi-ci/commit/82211da52d78419e5f7c853d6ed873230937a2db))
* **ci:** read the private fixture fleet with the app token ([#354](https://github.com/hyperi-io/hyperi-ci/issues/354)) ([9c16278](https://github.com/hyperi-io/hyperi-ci/commit/9c162788c4ac087dd4ae496f78484e41aff4c1cc))
* **container:** let build_args carry the release version ([#343](https://github.com/hyperi-io/hyperi-ci/issues/343)) ([57edb0b](https://github.com/hyperi-io/hyperi-ci/commit/57edb0b9dda4ce876185d08a4447814288821919)), closes [#342](https://github.com/hyperi-io/hyperi-ci/issues/342)
* **quality:** keep a bare exclude_paths name that is not at the root ([#340](https://github.com/hyperi-io/hyperi-ci/issues/340)) ([152a4c0](https://github.com/hyperi-io/hyperi-ci/commit/152a4c01c89f225cb877405786162f2037bc922e)), closes [#338](https://github.com/hyperi-io/hyperi-ci/issues/338)
* **quality:** let charset exclude data paths, honour exclude_paths ([#339](https://github.com/hyperi-io/hyperi-ci/issues/339)) ([cf45b0b](https://github.com/hyperi-io/hyperi-ci/commit/cf45b0b3f414d97e8257f15ceb8f24b5ae3e55ce)), closes [#337](https://github.com/hyperi-io/hyperi-ci/issues/337)
* **quality:** resolve root-relative doc links in lychee ([#341](https://github.com/hyperi-io/hyperi-ci/issues/341)) ([5fc9359](https://github.com/hyperi-io/hyperi-ci/commit/5fc9359610317d61ba3e0d3cef7782df53bf50e9))
* **quality:** retry pip-audit when the advisory DB cannot be reached ([#326](https://github.com/hyperi-io/hyperi-ci/issues/326)) ([6395718](https://github.com/hyperi-io/hyperi-ci/commit/6395718949356f511a88d3d724861d7bf30a96b1)), closes [#325](https://github.com/hyperi-io/hyperi-ci/issues/325)

## [2.10.13](https://github.com/hyperi-io/hyperi-ci/compare/v2.10.12...v2.10.13) (2026-09-24)

### Bug Fixes

* **audit:** check the inputs a person dispatches, not only the CLI's ([#299](https://github.com/hyperi-io/hyperi-ci/issues/299)) ([52f9f10](https://github.com/hyperi-io/hyperi-ci/commit/52f9f10c7d0f5ec8c0bb0bb19c3c2bee1c387e15)), closes [#285](https://github.com/hyperi-io/hyperi-ci/issues/285)
* **ci:** give Rust Quality 90 minutes, twice elastic's real run ([#315](https://github.com/hyperi-io/hyperi-ci/issues/315)) ([032a7cb](https://github.com/hyperi-io/hyperi-ci/commit/032a7cb57a4e6bf500b90269a5d0996add035c64)), closes [#300](https://github.com/hyperi-io/hyperi-ci/issues/300) [#300](https://github.com/hyperi-io/hyperi-ci/issues/300)
* **ci:** let a dispatch build the release tier without publishing ([#285](https://github.com/hyperi-io/hyperi-ci/issues/285)) ([bfbc470](https://github.com/hyperi-io/hyperi-ci/commit/bfbc470d275443311778ba2445fc40a459b4bd01)), closes [#257](https://github.com/hyperi-io/hyperi-ci/issues/257)
* **ci:** retry a tool download instead of failing the release on one 5xx ([#302](https://github.com/hyperi-io/hyperi-ci/issues/302)) ([13027a5](https://github.com/hyperi-io/hyperi-ci/commit/13027a51968ad083e8941d82234495f22b336505))
* **ci:** retry the interface gate's PyPI lookup instead of skipping on one 5xx ([#311](https://github.com/hyperi-io/hyperi-ci/issues/311)) ([a907492](https://github.com/hyperi-io/hyperi-ci/commit/a9074920821dd9e3234a62fb244bacc491f68437))
* **ci:** stop a hung job at its own limit, not GitHub's 360 minutes ([#300](https://github.com/hyperi-io/hyperi-ci/issues/300)) ([f6efe90](https://github.com/hyperi-io/hyperi-ci/commit/f6efe9014aed3113affe4961200114a6ccb89ab9)), closes [#262](https://github.com/hyperi-io/hyperi-ci/issues/262) [#262](https://github.com/hyperi-io/hyperi-ci/issues/262)
* **commit:** reject an empty message instead of crashing on it ([#318](https://github.com/hyperi-io/hyperi-ci/issues/318)) ([892d093](https://github.com/hyperi-io/hyperi-ci/commit/892d0933abe42500115e026990a7b8c1c60673a3)), closes [#184](https://github.com/hyperi-io/hyperi-ci/issues/184) [#317](https://github.com/hyperi-io/hyperi-ci/issues/317)
* **common:** retry a curl the backstop killed instead of raising ([#324](https://github.com/hyperi-io/hyperi-ci/issues/324)) ([cc2e105](https://github.com/hyperi-io/hyperi-ci/commit/cc2e10554654c701b7de54cd8037657f0555ee83)), closes [#320](https://github.com/hyperi-io/hyperi-ci/issues/320)
* **config:** tell a repo to move destinations_oss, never to delete it ([#322](https://github.com/hyperi-io/hyperi-ci/issues/322)) ([9d583f6](https://github.com/hyperi-io/hyperi-ci/commit/9d583f6599f3be80a515020f9aa8dfffd9539eaa)), closes [#184](https://github.com/hyperi-io/hyperi-ci/issues/184)
* **fleet:** keep a branch-CLI override marked for as long as it is set ([#321](https://github.com/hyperi-io/hyperi-ci/issues/321)) ([2a243fe](https://github.com/hyperi-io/hyperi-ci/commit/2a243fe4939ca92077f98bb116b359cd03046d28))
* **fleet:** wait for a fixture a rehearsal holds instead of sweeping it ([#319](https://github.com/hyperi-io/hyperi-ci/issues/319)) ([f15b98c](https://github.com/hyperi-io/hyperi-ci/commit/f15b98c6905121aa34bf63d01acfcc38df101182)), closes [#316](https://github.com/hyperi-io/hyperi-ci/issues/316)
* **quality:** write the osv-scanner ignore config outside the checkout ([#323](https://github.com/hyperi-io/hyperi-ci/issues/323)) ([c901054](https://github.com/hyperi-io/hyperi-ci/commit/c901054c7d2dd777f9816130683a32aa3258953c))
* report a rejected Slack webhook as a failed post ([#309](https://github.com/hyperi-io/hyperi-ci/issues/309)) ([c610382](https://github.com/hyperi-io/hyperi-ci/commit/c610382871047b22fcdfd60b011ed66a57e9d74e)), closes [#308](https://github.com/hyperi-io/hyperi-ci/issues/308)
* retry a Python-side fetch instead of failing on one 5xx ([#304](https://github.com/hyperi-io/hyperi-ci/issues/304)) ([28d662e](https://github.com/hyperi-io/hyperi-ci/commit/28d662e697a04e9c33237d9baada4bf3e0115863)), closes [#302](https://github.com/hyperi-io/hyperi-ci/issues/302) [#303](https://github.com/hyperi-io/hyperi-ci/issues/303)
* retry an APT codename probe instead of falling back on one 5xx ([#310](https://github.com/hyperi-io/hyperi-ci/issues/310)) ([76ec137](https://github.com/hyperi-io/hyperi-ci/commit/76ec1375ec7ff93f733984de01e4719cae7c75da)), closes [#306](https://github.com/hyperi-io/hyperi-ci/issues/306)
* stop retrying a fetch that failed with a 4xx ([#314](https://github.com/hyperi-io/hyperi-ci/issues/314)) ([4452a47](https://github.com/hyperi-io/hyperi-ci/commit/4452a47a684491269145f2a7ad4f0aae601c3dbc)), closes [#312](https://github.com/hyperi-io/hyperi-ci/issues/312)

## [2.10.12](https://github.com/hyperi-io/hyperi-ci/compare/v2.10.11...v2.10.12) (2026-09-24)

### Bug Fixes

* **ci:** let a pod-scoped runner contain the buildx builder ([#289](https://github.com/hyperi-io/hyperi-ci/issues/289)) ([df24402](https://github.com/hyperi-io/hyperi-ci/commit/df24402b78067b7d122908b3dcbbd9aac2e0067e)), closes [#284](https://github.com/hyperi-io/hyperi-ci/issues/284)
* **ci:** let a repo-variable skip-optimize reach the release tail ([2551886](https://github.com/hyperi-io/hyperi-ci/commit/25518864e697e8ec9c70a4b5f492918feb706981))
* **ci:** teach the release tail and the build the optimize-tier ask ([478c092](https://github.com/hyperi-io/hyperi-ci/commit/478c092d00330d000450559e69e9276982bb53f5)), closes [#257](https://github.com/hyperi-io/hyperi-ci/issues/257)
* **generate:** report a producer that cannot be started ([d6e3acd](https://github.com/hyperi-io/hyperi-ci/commit/d6e3acd8f42bfb4754453ea175e40a1c6c7b303d))
* **logging:** keep env-style credentials masked in our logs ([#293](https://github.com/hyperi-io/hyperi-ci/issues/293)) ([36c072a](https://github.com/hyperi-io/hyperi-ci/commit/36c072ab998012fa60f9a5c2f33030efc553f957)), closes [#255](https://github.com/hyperi-io/hyperi-ci/issues/255)
* **logging:** no log line can start a workflow command ([#295](https://github.com/hyperi-io/hyperi-ci/issues/295)) ([592119d](https://github.com/hyperi-io/hyperi-ci/commit/592119df47ee987251951a0f8d7f53917170a7a3))
* **logging:** report each CI event once, through one function ([#297](https://github.com/hyperi-io/hyperi-ci/issues/297)) ([d834b83](https://github.com/hyperi-io/hyperi-ci/commit/d834b832cdc78987140b75d0d412f248d4f258f0)), closes [#296](https://github.com/hyperi-io/hyperi-ci/issues/296)
* **logging:** stop the secret scrubber eating our own config warnings ([b5c1c85](https://github.com/hyperi-io/hyperi-ci/commit/b5c1c8576284147a19064d3dd95c2bc4419e56df)), closes [#255](https://github.com/hyperi-io/hyperi-ci/issues/255)
* **logs:** give up on a job-id lookup that never answers ([073444f](https://github.com/hyperi-io/hyperi-ci/commit/073444f258f4bd089980ce9e691ba2af5a8cb81a))
* **logs:** read a reusable-workflow job from its whole log ([64b7694](https://github.com/hyperi-io/hyperi-ci/commit/64b7694d6bab2ba52e848c454f30eb68dceaa832))
* pin the calls the encoding guard could not see ([#287](https://github.com/hyperi-io/hyperi-ci/issues/287)) ([48fba94](https://github.com/hyperi-io/hyperi-ci/commit/48fba946949afc5017f3f0badfb4786827933750)), closes [#275](https://github.com/hyperi-io/hyperi-ci/issues/275) [#275](https://github.com/hyperi-io/hyperi-ci/issues/275)
* pin the encoding of every text-mode call ([cc688ad](https://github.com/hyperi-io/hyperi-ci/commit/cc688ad256a3f58eb8f11bff396c4c97ee1c71ae)), closes [#275](https://github.com/hyperi-io/hyperi-ci/issues/275)
* **quality:** announce a force-skip once, and escaped ([#294](https://github.com/hyperi-io/hyperi-ci/issues/294)) ([589cc67](https://github.com/hyperi-io/hyperi-ci/commit/589cc67e2b0387ea5dbb8f5875b855bf781253ca)), closes [#286](https://github.com/hyperi-io/hyperi-ci/issues/286)
* **quality:** announce a relaxed gate once, and never raw ([683f2b9](https://github.com/hyperi-io/hyperi-ci/commit/683f2b9cbafc88378b29be87ace6c17773c6b136))
* **quality:** disabling the stage owes a reason ([fc52e88](https://github.com/hyperi-io/hyperi-ci/commit/fc52e8830301849aa1753ae41c1260ca0a71ea01)), closes [#250](https://github.com/hyperi-io/hyperi-ci/issues/250) [#270](https://github.com/hyperi-io/hyperi-ci/issues/270)
* **release:** the unoptimised banner reads a config skip too ([86b974b](https://github.com/hyperi-io/hyperi-ci/commit/86b974ba219e6ba57a823136d1cf788a5a33102f))
* **tests:** keep test git calls off the repo running the suite ([c4f5355](https://github.com/hyperi-io/hyperi-ci/commit/c4f5355dc876692c95bdf8b73e207a54897d6429))

## [2.10.11](https://github.com/hyperi-io/hyperi-ci/compare/v2.10.10...v2.10.11) (2026-09-23)

### Bug Fixes

* **ci:** a negative case passes only when its tool failed ([01f529f](https://github.com/hyperi-io/hyperi-ci/commit/01f529fab376d31e8e54035c5a81b109e417c771))
* **ci:** build arm64 without publishing, and on a release-worthy merge ([#251](https://github.com/hyperi-io/hyperi-ci/issues/251)) ([2dd38d9](https://github.com/hyperi-io/hyperi-ci/commit/2dd38d98b8948e94b6135bbd88f953971b99501b)), closes [#249](https://github.com/hyperi-io/hyperi-ci/issues/249)
* **ci:** check a planted patch still applies, and let a case wait on a release ([#258](https://github.com/hyperi-io/hyperi-ci/issues/258)) ([cf19912](https://github.com/hyperi-io/hyperi-ci/commit/cf19912542fc17ab44554baad175d132be7908de)), closes [#219](https://github.com/hyperi-io/hyperi-ci/issues/219)
* **ci:** give the negative-case commits an identity so they can run ([469a942](https://github.com/hyperi-io/hyperi-ci/commit/469a942e5a0c5da1971b694daff1db3ff6e4b051))
* **ci:** leave a fixture as the rehearsal found it ([bbea920](https://github.com/hyperi-io/hyperi-ci/commit/bbea920fa95cbaa602067ebb455ecbf3ac9e1a03)), closes [#260](https://github.com/hyperi-io/hyperi-ci/issues/260)
* **ci:** let a proven failure outrank an inconclusive neighbour ([cd92033](https://github.com/hyperi-io/hyperi-ci/commit/cd920334a686dabda56f85940f03b68d5ea3edb2))
* **ci:** never pin a negative-case CLI whose override could not be read ([b833631](https://github.com/hyperi-io/hyperi-ci/commit/b833631ff3addd01da594262e85ed4ae7e601809)), closes [#269](https://github.com/hyperi-io/hyperi-ci/issues/269)
* **ci:** read a job log that carries terminal colour ([2070d3f](https://github.com/hyperi-io/hyperi-ci/commit/2070d3fa9f202ca014a2e463078ec1d8120aa044))
* **ci:** refuse a negative-case branch outside expect-fail/ ([74f3473](https://github.com/hyperi-io/hyperi-ci/commit/74f34732430257ccaa13946e0983bef4cf982600))
* **ci:** rerun a rehearsal only when it lost the merge-ref race ([27cfa72](https://github.com/hyperi-io/hyperi-ci/commit/27cfa72740ea55e261bf35e6fc2dc0ba9dca78ad)), closes [#260](https://github.com/hyperi-io/hyperi-ci/issues/260)
* **ci:** retry a failed run read in the negative-case poll ([1845aca](https://github.com/hyperi-io/hyperi-ci/commit/1845acaea4f00fc8805307bd0a8e61ac0d58833f))
* **ci:** run the planted failures, and refuse the ones that go green ([#219](https://github.com/hyperi-io/hyperi-ci/issues/219)) ([#246](https://github.com/hyperi-io/hyperi-ci/issues/246)) ([c603b20](https://github.com/hyperi-io/hyperi-ci/commit/c603b20462a1ef0b0f41beb66b705dcf7549f177))
* **ci:** say why a negative case's log could not be read, and retry it ([bb9ecea](https://github.com/hyperi-io/hyperi-ci/commit/bb9eceae4c35f7960760a2d87e9f5fd7962350de))
* **ci:** stream the generate producer so a hang leaves evidence ([e5bbc67](https://github.com/hyperi-io/hyperi-ci/commit/e5bbc67cbeed1e032ae3d82d78c49b03349fb9d8)), closes [#262](https://github.com/hyperi-io/hyperi-ci/issues/262) [#262](https://github.com/hyperi-io/hyperi-ci/issues/262) [#261](https://github.com/hyperi-io/hyperi-ci/issues/261) [#262](https://github.com/hyperi-io/hyperi-ci/issues/262)
* **cli:** say which hyperi-ci version a CI run resolved ([3f5ae40](https://github.com/hyperi-io/hyperi-ci/commit/3f5ae40bf30180ce493b766ad1666088ba947d50))
* **config:** declare build.rust.arm64_on_main in the shipped defaults ([21c63bd](https://github.com/hyperi-io/hyperi-ci/commit/21c63bdd62de55ee48dc58f90aa2a4d7477d6df7))
* **docs-lint:** let doc_paths: blocking fail a broken link again ([8040b7b](https://github.com/hyperi-io/hyperi-ci/commit/8040b7bb09f7f5ae5abd758d041bee0c975ee8ee))
* **docs-lint:** try the lychee install once per run, not twice ([abb9ae7](https://github.com/hyperi-io/hyperi-ci/commit/abb9ae7ab900c5e4cebaa82b77794fa45eabc367))
* **logs:** let a job id pin the run it belongs to ([15718e8](https://github.com/hyperi-io/hyperi-ci/commit/15718e8ea2a47c7784a9cb0d8934d8f09b65cb89))
* **logs:** match reusable-workflow jobs, and never print nothing silently ([226985b](https://github.com/hyperi-io/hyperi-ci/commit/226985bf44855f7502bec9da990688d9c6ab7c0d))
* **logs:** say a run is unfinished instead of Not Found ([e9cdbdb](https://github.com/hyperi-io/hyperi-ci/commit/e9cdbdb49ab77a202cf24450938d0ca7287c0cbc)), closes [#254](https://github.com/hyperi-io/hyperi-ci/issues/254)
* **quality:** escape the gate-downgrade annotations ([534496a](https://github.com/hyperi-io/hyperi-ci/commit/534496a1c19ec04f4da1c6a4bfc0bf9f4c55d480)), closes [#259](https://github.com/hyperi-io/hyperi-ci/issues/259)
* **quality:** fail a blocking osv-scanner that is missing in CI ([f6c2da3](https://github.com/hyperi-io/hyperi-ci/commit/f6c2da35701d954c525ecdca807bfad33ad4f198))
* **quality:** hold the Go security gates to the reason rule ([7350f98](https://github.com/hyperi-io/hyperi-ci/commit/7350f98c95cf689a14ac6cda4fc9db0c581ec555)), closes [#259](https://github.com/hyperi-io/hyperi-ci/issues/259)
* **quality:** install lychee so the doc-link check can run ([be5dbc5](https://github.com/hyperi-io/hyperi-ci/commit/be5dbc50cc4ac54488f2d442f100e129d98de7a4))
* **quality:** pin ty and run it in the project's environment ([ddb64fe](https://github.com/hyperi-io/hyperi-ci/commit/ddb64fe4d8cb2cab1e2c202299dd019e274b5693))
* **quality:** read a tool that could not start as unchecked, not as findings ([d1b3a9f](https://github.com/hyperi-io/hyperi-ci/commit/d1b3a9f1953d437db2a950a3ae1432b9753808c6))
* **quality:** reject an unknown semgrep mode like every other gate ([c468afe](https://github.com/hyperi-io/hyperi-ci/commit/c468afed4aa46da15b2cbed3cf133bf0c74d8eba))
* **quality:** show a warn-tier tool's stderr, not just its stdout ([ab4632d](https://github.com/hyperi-io/hyperi-ci/commit/ab4632d1ba83ef0db8b98e398fc8433be881385e))
* **quality:** stop reading code in a fence as a markdown link ([48044d9](https://github.com/hyperi-io/hyperi-ci/commit/48044d9d8ae136932ad5528ccf935888eee44cdd))
* **rust:** merge the PGO profile with rustc's own llvm-profdata ([2854028](https://github.com/hyperi-io/hyperi-ci/commit/285402871b611eefa0aaa39dd48ec6a072b8fcb1))
* **rust:** name which llvm-profdata the PGO merge resolved ([e8ec249](https://github.com/hyperi-io/hyperi-ci/commit/e8ec2492d06baf2878f69a8d7841df36a84c454d))
* **rust:** reach the PATH llvm-profdata when rustup is absent ([826ee78](https://github.com/hyperi-io/hyperi-ci/commit/826ee78ebf477331c91d87b440154e956641729b))
* **test:** run the default-push tests in their own repo ([d17cd45](https://github.com/hyperi-io/hyperi-ci/commit/d17cd45b30bdf14b03c13c7de2ab8772ad22a4b8))
* **ts:** stream turbo output so a cancelled test run keeps its log ([b02e374](https://github.com/hyperi-io/hyperi-ci/commit/b02e37404dd749196bdf6104d46295399c9a9274)), closes [#265](https://github.com/hyperi-io/hyperi-ci/issues/265)

## [2.10.10](https://github.com/hyperi-io/hyperi-ci/compare/v2.10.9...v2.10.10) (2026-09-23)

### Bug Fixes

* **quality:** scope the feature matrix per workspace member ([657ed5c](https://github.com/hyperi-io/hyperi-ci/commit/657ed5c6a38602bb461836b9864975c85b02cf6c))
* **rust:** guard the copied cargo-pgo BOLT flags ([#245](https://github.com/hyperi-io/hyperi-ci/issues/245)) ([c423fe3](https://github.com/hyperi-io/hyperi-ci/commit/c423fe373005047474e74334d77d19f0027c517f)), closes [#240](https://github.com/hyperi-io/hyperi-ci/issues/240)

## [2.10.9](https://github.com/hyperi-io/hyperi-ci/compare/v2.10.8...v2.10.9) (2026-09-23)

### Bug Fixes

* **ci:** make the fixture fleet a gate, not a list ([#241](https://github.com/hyperi-io/hyperi-ci/issues/241)) ([ff6fb04](https://github.com/hyperi-io/hyperi-ci/commit/ff6fb0493f03861b068e5d83edf22aca5daec637)), closes [#238](https://github.com/hyperi-io/hyperi-ci/issues/238) [#215](https://github.com/hyperi-io/hyperi-ci/issues/215)
* **rust:** drop A53 veneers so aarch64 can BOLT ([#242](https://github.com/hyperi-io/hyperi-ci/issues/242)) ([627cb16](https://github.com/hyperi-io/hyperi-ci/commit/627cb168fc8bbe70ac86c98e9adb36af8b01749f)), closes [#240](https://github.com/hyperi-io/hyperi-ci/issues/240)

## [2.10.8](https://github.com/hyperi-io/hyperi-ci/compare/v2.10.7...v2.10.8) (2026-09-23)

### Bug Fixes

* **gate:** let the interface gate retire what nothing consumes ([#236](https://github.com/hyperi-io/hyperi-ci/issues/236)) ([93e62d1](https://github.com/hyperi-io/hyperi-ci/commit/93e62d1fe738041c4ba1dc05d98ac44987e9e373))
* **rust:** put llvm-profdata on PATH before the workload runs ([#237](https://github.com/hyperi-io/hyperi-ci/issues/237)) ([f80c76b](https://github.com/hyperi-io/hyperi-ci/commit/f80c76bec2eaab04b4d3c3c3855ff5ad718267f4))

## [2.10.7](https://github.com/hyperi-io/hyperi-ci/compare/v2.10.6...v2.10.7) (2026-09-23)

### Bug Fixes

* **gate:** warn when main is carrying an unreleased release ([#234](https://github.com/hyperi-io/hyperi-ci/issues/234)) ([3c9d658](https://github.com/hyperi-io/hyperi-ci/commit/3c9d6580335199ddff255e63d3e7a233046c802c))
* **gitleaks:** catch a config that blinds the scan, not just a rule-less one ([#166](https://github.com/hyperi-io/hyperi-ci/issues/166)) ([ca5d308](https://github.com/hyperi-io/hyperi-ci/commit/ca5d308c83a9896e7d86415a2ce9217a8855e3aa)), closes [#67](https://github.com/hyperi-io/hyperi-ci/issues/67) [#67](https://github.com/hyperi-io/hyperi-ci/issues/67)
* **rust:** read the machine arch, so an arm64 runner is not its own cross build ([#235](https://github.com/hyperi-io/hyperi-ci/issues/235)) ([993a55d](https://github.com/hyperi-io/hyperi-ci/commit/993a55d7a74a9546b08cdae02b473385b4ab231e))

## [2.10.6](https://github.com/hyperi-io/hyperi-ci/compare/v2.10.5...v2.10.6) (2026-09-23)

### Bug Fixes

* **ci:** ask PyPI what is published, then make the gate block ([#206](https://github.com/hyperi-io/hyperi-ci/issues/206)) ([1b5875c](https://github.com/hyperi-io/hyperi-ci/commit/1b5875ccbfb92a643af282e2405208f7467abe0d)), closes [#181](https://github.com/hyperi-io/hyperi-ci/issues/181)
* **ci:** cargo-llvm-cov needs its subcommand name before a flag ([#222](https://github.com/hyperi-io/hyperi-ci/issues/222)) ([fe5048d](https://github.com/hyperi-io/hyperi-ci/commit/fe5048d5a05d3b4ffd4162c11b328096dd4b182d)), closes [#213](https://github.com/hyperi-io/hyperi-ci/issues/213)
* **ci:** put the fixture fleet in config, and check it against the org ([#225](https://github.com/hyperi-io/hyperi-ci/issues/225)) ([301d4c0](https://github.com/hyperi-io/hyperi-ci/commit/301d4c0545cd27889c4c1f08c0d678bde5d30047)), closes [#215](https://github.com/hyperi-io/hyperi-ci/issues/215) [#219](https://github.com/hyperi-io/hyperi-ci/issues/219)
* **ci:** stop the Go cache warning in a repo with no go.mod ([#204](https://github.com/hyperi-io/hyperi-ci/issues/204)) ([b45fa8c](https://github.com/hyperi-io/hyperi-ci/commit/b45fa8c05dc455f86f717a629f9981566cb7e6a9))
* **config:** declare local_gates in defaults, so it can be found ([#229](https://github.com/hyperi-io/hyperi-ci/issues/229)) ([13199a9](https://github.com/hyperi-io/hyperi-ci/commit/13199a9f182d983797f6eca2daf3172464ab0ce7))
* **container:** survive cargo being absent where it was never installed ([#220](https://github.com/hyperi-io/hyperi-ci/issues/220)) ([1e56bd8](https://github.com/hyperi-io/hyperi-ci/commit/1e56bd8802972196d00a3e6b0476e20f3b402ccb)), closes [#207](https://github.com/hyperi-io/hyperi-ci/issues/207)
* **push:** refuse an impossible push before running the suite, not after ([#211](https://github.com/hyperi-io/hyperi-ci/issues/211)) ([e00a8da](https://github.com/hyperi-io/hyperi-ci/commit/e00a8da2b9a1693c850102c1aecbed6552943fbd)), closes [#210](https://github.com/hyperi-io/hyperi-ci/issues/210)
* **quality:** ban the look-alike dashes and the spaces that are not spaces ([#202](https://github.com/hyperi-io/hyperi-ci/issues/202)) ([62e34f4](https://github.com/hyperi-io/hyperi-ci/commit/62e34f4ab0deefeeec8d0ab594bd2bb0d001e92f)), closes [#169](https://github.com/hyperi-io/hyperi-ci/issues/169)
* **quality:** honour a nested path in quality.exclude_paths ([#221](https://github.com/hyperi-io/hyperi-ci/issues/221)) ([bca602c](https://github.com/hyperi-io/hyperi-ci/commit/bca602cab8ffb58894126f2b25fd13504f938c93))
* **rust:** install the semver checker, and read its exit code properly ([#203](https://github.com/hyperi-io/hyperi-ci/issues/203)) ([113ea15](https://github.com/hyperi-io/hyperi-ci/commit/113ea1543d1842ab4ad312309e59feefbb2b6e6d)), closes [#186](https://github.com/hyperi-io/hyperi-ci/issues/186) [#199](https://github.com/hyperi-io/hyperi-ci/issues/199)
* **rust:** say loudly when coverage was asked for and did not run ([#205](https://github.com/hyperi-io/hyperi-ci/issues/205)) ([146c707](https://github.com/hyperi-io/hyperi-ci/commit/146c7073c8d6dde6ee9a6f9ebc1e6a5ea7c3cf6f)), closes [#200](https://github.com/hyperi-io/hyperi-ci/issues/200) [#140](https://github.com/hyperi-io/hyperi-ci/issues/140) [#184](https://github.com/hyperi-io/hyperi-ci/issues/184) [#184](https://github.com/hyperi-io/hyperi-ci/issues/184)
* **tests:** name every test that skipped in CI ([#226](https://github.com/hyperi-io/hyperi-ci/issues/226)) ([df3596f](https://github.com/hyperi-io/hyperi-ci/commit/df3596f90857e4f6c6137ea0e25b37fa8526c9f7)), closes [#215](https://github.com/hyperi-io/hyperi-ci/issues/215) [#219](https://github.com/hyperi-io/hyperi-ci/issues/219) [#166](https://github.com/hyperi-io/hyperi-ci/issues/166)
* three checks that never ran, found while clearing the board ([#232](https://github.com/hyperi-io/hyperi-ci/issues/232)) ([9490d5e](https://github.com/hyperi-io/hyperi-ci/commit/9490d5e9e229a5db82deaaaf79725b6eb3be55a0)), closes [#199](https://github.com/hyperi-io/hyperi-ci/issues/199) [#140](https://github.com/hyperi-io/hyperi-ci/issues/140)

## [2.10.5](https://github.com/hyperi-io/hyperi-ci/compare/v2.10.4...v2.10.5) (2026-09-22)

### Bug Fixes

* **ci:** catch a workflow calling a subcommand the published CLI lacks ([#196](https://github.com/hyperi-io/hyperi-ci/issues/196)) ([de297f3](https://github.com/hyperi-io/hyperi-ci/commit/de297f3d808bc63440c3a507fd09a06d8c1d36ac)), closes [#181](https://github.com/hyperi-io/hyperi-ci/issues/181)
* **ci:** let the release tail see whether optimisation ran ([#180](https://github.com/hyperi-io/hyperi-ci/issues/180)) ([a87e206](https://github.com/hyperi-io/hyperi-ci/commit/a87e206b85baa53c999012d358a2ef9564ecf931))
* **ci:** publish a gate context a skipped check cannot satisfy ([#191](https://github.com/hyperi-io/hyperi-ci/issues/191)) ([c8bf404](https://github.com/hyperi-io/hyperi-ci/commit/c8bf4048e1409a64062bdc20e4c47846b9c6bbe5)), closes [#177](https://github.com/hyperi-io/hyperi-ci/issues/177)
* **ci:** refuse the gate when the plan failed or reported nothing ([#197](https://github.com/hyperi-io/hyperi-ci/issues/197)) ([cfb080e](https://github.com/hyperi-io/hyperi-ci/commit/cfb080ec15ed25fd879fefb2097364bc5f857e23)), closes [#191](https://github.com/hyperi-io/hyperi-ci/issues/191) [#177](https://github.com/hyperi-io/hyperi-ci/issues/177)
* **ci:** run checks on a fork PR, mark an unoptimised release, sweep the header dash ([#182](https://github.com/hyperi-io/hyperi-ci/issues/182)) ([897450c](https://github.com/hyperi-io/hyperi-ci/commit/897450ccac6a940d6b281abb3076ad121583f4f0)), closes [#169](https://github.com/hyperi-io/hyperi-ci/issues/169) [#176](https://github.com/hyperi-io/hyperi-ci/issues/176) [#177](https://github.com/hyperi-io/hyperi-ci/issues/177)
* **python:** say why five files keep a deferred-annotations import ([#194](https://github.com/hyperi-io/hyperi-ci/issues/194)) ([80110c4](https://github.com/hyperi-io/hyperi-ci/commit/80110c4920e39c4f9adfdc32c42b10bad4fcb275)), closes [#184](https://github.com/hyperi-io/hyperi-ci/issues/184)
* **quality:** catch a Rust repo that cannot ship its own rustflags ([#190](https://github.com/hyperi-io/hyperi-ci/issues/190)) ([b286c8a](https://github.com/hyperi-io/hyperi-ci/commit/b286c8a43971f2ceabb22c116aa59b4da5f62fd0)), closes [#178](https://github.com/hyperi-io/hyperi-ci/issues/178)
* **quality:** catch the other forms git excludes a directory by ([#201](https://github.com/hyperi-io/hyperi-ci/issues/201)) ([609b892](https://github.com/hyperi-io/hyperi-ci/commit/609b892cc9d063696aea1045046e26b2fa905d60)), closes [#178](https://github.com/hyperi-io/hyperi-ci/issues/178)
* **quality:** enforce the ASCII-only rule at last ([#195](https://github.com/hyperi-io/hyperi-ci/issues/195)) ([5a40b57](https://github.com/hyperi-io/hyperi-ci/commit/5a40b578f41e7af28cec067c1be82cefaa186fbd)), closes [#169](https://github.com/hyperi-io/hyperi-ci/issues/169) [#169](https://github.com/hyperi-io/hyperi-ci/issues/169)
* **quality:** lint our own docstrings, not just everyone else's ([#187](https://github.com/hyperi-io/hyperi-ci/issues/187)) ([4c75593](https://github.com/hyperi-io/hyperi-ci/commit/4c75593d59b005869bc0eddba9c28dd9a8bccfc7))
* **quality:** scan .github, and skip only this charset module ([#198](https://github.com/hyperi-io/hyperi-ci/issues/198)) ([c38bfac](https://github.com/hyperi-io/hyperi-ci/commit/c38bfac32c1f38964e4b21486f71e32d63b05841)), closes [#169](https://github.com/hyperi-io/hyperi-ci/issues/169)
* **rust:** check a library release for an unannounced breaking change ([#193](https://github.com/hyperi-io/hyperi-ci/issues/193)) ([19f6918](https://github.com/hyperi-io/hyperi-ci/commit/19f6918e7c55ef37f93e39902fbd40c5b54f566b)), closes [#186](https://github.com/hyperi-io/hyperi-ci/issues/186)
* **rust:** say loudly when the semver check did not run ([#200](https://github.com/hyperi-io/hyperi-ci/issues/200)) ([4049dcd](https://github.com/hyperi-io/hyperi-ci/commit/4049dcd52dcf8725b92333f07653bfb73d6304f4)), closes [#186](https://github.com/hyperi-io/hyperi-ci/issues/186) [#199](https://github.com/hyperi-io/hyperi-ci/issues/199)

## [2.10.4](https://github.com/hyperi-io/hyperi-ci/compare/v2.10.3...v2.10.4) (2026-09-22)

### Bug Fixes

* **cli:** reach runs and workflows the wrapper does not own ([d2dd5fb](https://github.com/hyperi-io/hyperi-ci/commit/d2dd5fbf94df0828e8ef94bde1c153b6716cdb93)), closes [#101](https://github.com/hyperi-io/hyperi-ci/issues/101)
* **cli:** say so when this build is not the latest release ([c64958b](https://github.com/hyperi-io/hyperi-ci/commit/c64958bfc4dc4c8f788874a9c54104e1c4bd94a1)), closes [#163](https://github.com/hyperi-io/hyperi-ci/issues/163)
* **config:** read the declared repo classification ([3c0feb5](https://github.com/hyperi-io/hyperi-ci/commit/3c0feb585a60cd32c5e192dabd08db2c483bcc05))
* **deps:** claim the service-prefixed compose files ([90085af](https://github.com/hyperi-io/hyperi-ci/commit/90085af0a6383363a35cd0a83d7985ef69f811dd)), closes [#153](https://github.com/hyperi-io/hyperi-ci/issues/153)
* **docs:** point the cascade at where the config actually lives ([#175](https://github.com/hyperi-io/hyperi-ci/issues/175)) ([77573f5](https://github.com/hyperi-io/hyperi-ci/commit/77573f5edbff6423872a21668b87b18f47938db4))
* **quality:** check the docs the way the code is checked ([88080bd](https://github.com/hyperi-io/hyperi-ci/commit/88080bdc7650ebdbc9414367688f7b19685e3168))
* **quality:** correct the extend-exclude floor ([ea1d8a0](https://github.com/hyperi-io/hyperi-ci/commit/ea1d8a0c9e5cfdba93ce29cfd250b49a26c9b477)), closes [#162](https://github.com/hyperi-io/hyperi-ci/issues/162)
* **quality:** give a compose-only repo a linting entry point ([1cbaa89](https://github.com/hyperi-io/hyperi-ci/commit/1cbaa89fd9bf4598c3ad1be0d5f83fa8212dba56))
* **release:** close a version's failure issue when a retry ships it ([f98e721](https://github.com/hyperi-io/hyperi-ci/commit/f98e721ef8817cf928306f54b30536da2531a82a)), closes [#160](https://github.com/hyperi-io/hyperi-ci/issues/160)
* **release:** release from a prerelease branch ([1309d4c](https://github.com/hyperi-io/hyperi-ci/commit/1309d4c1ac725a8a7dda87cc4749a86bc9174fe4)), closes [#37](https://github.com/hyperi-io/hyperi-ci/issues/37) [#158](https://github.com/hyperi-io/hyperi-ci/issues/158) [#143](https://github.com/hyperi-io/hyperi-ci/issues/143) [#144](https://github.com/hyperi-io/hyperi-ci/issues/144)
* **rust:** default a release to PGO and BOLT ([a58a9a8](https://github.com/hyperi-io/hyperi-ci/commit/a58a9a83e4ce668c0d99b22f1cf362c8ed416a68)), closes [#143](https://github.com/hyperi-io/hyperi-ci/issues/143)
* **rust:** fail a release whose requested PGO or BOLT did not run ([2bf71db](https://github.com/hyperi-io/hyperi-ci/commit/2bf71db39da05d50214369953dc21a9d411a4404)), closes [#133](https://github.com/hyperi-io/hyperi-ci/issues/133)
* **rust:** give the PGO workload its duration and a setup step off the clock ([22be415](https://github.com/hyperi-io/hyperi-ci/commit/22be4158ef449a156ba2837fcb08c0798806d22a)), closes [#135](https://github.com/hyperi-io/hyperi-ci/issues/135)
* **rust:** refuse to release a skipped-optimisation build without consent ([d793bd4](https://github.com/hyperi-io/hyperi-ci/commit/d793bd4cf1599654fa1b3e55e140dc33189de172)), closes [#158](https://github.com/hyperi-io/hyperi-ci/issues/158)
* **rust:** resolve lld in every PGO stage and retry a big aarch64 link with mold ([b87a131](https://github.com/hyperi-io/hyperi-ci/commit/b87a1310fec17ecfd994649a61aaf431ba964cb4)), closes [#142](https://github.com/hyperi-io/hyperi-ci/issues/142)
* **rust:** ship BOLT's output and pin the cargo-pgo that makes it ([f812aec](https://github.com/hyperi-io/hyperi-ci/commit/f812aec888a9102dab1fb0fadd214eea721274ea)), closes [#136](https://github.com/hyperi-io/hyperi-ci/issues/136) [#136](https://github.com/hyperi-io/hyperi-ci/issues/136) [#137](https://github.com/hyperi-io/hyperi-ci/issues/137) [#135](https://github.com/hyperi-io/hyperi-ci/issues/135)
* **scripts:** read the rehearsal run job by job, and call a timeout inconclusive ([79863b3](https://github.com/hyperi-io/hyperi-ci/commit/79863b34929affcd831385620eb1bafa1c9ee696))
* **test:** derive pytest worker count from the host ([49b1b47](https://github.com/hyperi-io/hyperi-ci/commit/49b1b47e743b5617c9036f0e9530abbb1823d3f4)), closes [scalo-py#29](https://github.com/hyperi-io/scalo-py/issues/29)
* **watch:** list skipped jobs apart from the jobs that ran ([491b6e1](https://github.com/hyperi-io/hyperi-ci/commit/491b6e1c0fe1b30a02e45dd13625aaa7b77557c9)), closes [#71](https://github.com/hyperi-io/hyperi-ci/issues/71)

## [2.10.1](https://github.com/hyperi-io/hyperi-ci/compare/v2.10.0...v2.10.1) (2026-09-17)

### Bug Fixes

* **release:** honour a destination opt-out written the old way ([559fe67](https://github.com/hyperi-io/hyperi-ci/commit/559fe670cb37bc933af4951c69187fd9410e4ce3))
* **release:** run the release stage and name the job for it ([809db18](https://github.com/hyperi-io/hyperi-ci/commit/809db185dd8c91cc8b14c147f265e1f497433e9d)), closes [#151](https://github.com/hyperi-io/hyperi-ci/issues/151)

## [2.10.0](https://github.com/hyperi-io/hyperi-ci/compare/v2.9.28...v2.10.0) (2026-09-17)

### Features

* **release:** standardise on release, keeping every old spelling working ([d5f168a](https://github.com/hyperi-io/hyperi-ci/commit/d5f168a50758bda1b74d61b4990c735af80d3d63)), closes [#151](https://github.com/hyperi-io/hyperi-ci/issues/151) [#149](https://github.com/hyperi-io/hyperi-ci/issues/149)

### Bug Fixes

* **ci:** build and test on the version the project declares ([6952598](https://github.com/hyperi-io/hyperi-ci/commit/69525983f9f894ab722cdb51fa1b3c9fbea395da)), closes [#150](https://github.com/hyperi-io/hyperi-ci/issues/150)
* **ci:** run checks on release-worthy pushes and key the build tier off will-publish ([ca09b1f](https://github.com/hyperi-io/hyperi-ci/commit/ca09b1fcd69da83b46c412d8fd16260c40b85644))
* **container:** default generated Dockerfiles to python 3.14 ([58650ff](https://github.com/hyperi-io/hyperi-ci/commit/58650ff7b46b9a8fe2edee6a849c9c7cbdb9dd4f))
* **python:** move the baseline to 3.14 ([661457d](https://github.com/hyperi-io/hyperi-ci/commit/661457d4fd957b9bd1f0fba44497b27cdde853cf))
* **release:** move the internals off the publish spelling ([8da570c](https://github.com/hyperi-io/hyperi-ci/commit/8da570c499e26e45e3eac9ea33f8abef2c919cf2))
* **tests:** widen the central-default helper's return type ([1d1157e](https://github.com/hyperi-io/hyperi-ci/commit/1d1157e5536d35bf0836166e3e102fce68ce4ed5))

## [2.9.28](https://github.com/hyperi-io/hyperi-ci/compare/v2.9.27...v2.9.28) (2026-09-16)

### Bug Fixes

* **channels:** drop the spike channel ([cacbef7](https://github.com/hyperi-io/hyperi-ci/commit/cacbef7e76c19e07bfe4a8f4dfd4fe21db33f804))
* **release:** declare a beta prerelease branch in the central config ([bfa6d45](https://github.com/hyperi-io/hyperi-ci/commit/bfa6d450b0efaf0906a5a1e2440ce3120e9b9d24))
* **version:** skip prerelease tags in the remaining version readers ([d1f39a8](https://github.com/hyperi-io/hyperi-ci/commit/d1f39a8558c3139672441343c9b114018bc47e7d))
* **version:** skip prerelease tags when resolving the latest version ([eed072b](https://github.com/hyperi-io/hyperi-ci/commit/eed072b55aa49c76332d734d342ef5f94abf20d3))

## [2.9.27](https://github.com/hyperi-io/hyperi-ci/compare/v2.9.26...v2.9.27) (2026-09-16)

### Bug Fixes

* **build:** add a skip-optimize switch ([6fe399d](https://github.com/hyperi-io/hyperi-ci/commit/6fe399d05a1a415946de591478d713b25f3996a3))
* **deps:** enforce runtime, Helm and Python tool pins from the SSoT ([3521937](https://github.com/hyperi-io/hyperi-ci/commit/35219371b00cfd675bc9336197b46ad412d762a3))
* **deps:** update dependencies, CI pins and the LLVM toolchain ([7a76637](https://github.com/hyperi-io/hyperi-ci/commit/7a766373839ebf759114f428bad641a7eb716128))
* **dispatch:** honour --project-dir for every stage ([6240c28](https://github.com/hyperi-io/hyperi-ci/commit/6240c287022871e62a7bf024637c871cf288b30c)), closes [#109](https://github.com/hyperi-io/hyperi-ci/issues/109)
* **logs:** download the run's log archive instead of its artefacts, and say why when it fails ([#119](https://github.com/hyperi-io/hyperi-ci/issues/119)) ([fe6b385](https://github.com/hyperi-io/hyperi-ci/commit/fe6b385fc2e83ca9c77f1b0d35a571902498d073))
* **quality:** allowlist PGP key fingerprints in gitleaks ([36437f4](https://github.com/hyperi-io/hyperi-ci/commit/36437f423f714bf14d5f6d810903118c3ee22799))
* **quality:** keep Markdown out of the ruff format gate ([9568822](https://github.com/hyperi-io/hyperi-ci/commit/95688227faabe3b6f8c156cd6c1147aa792a883f))
* **release-tail:** install uv before the checkout so a failed release is still recorded ([#118](https://github.com/hyperi-io/hyperi-ci/issues/118)) ([8f61b7a](https://github.com/hyperi-io/hyperi-ci/commit/8f61b7aebacf9e7a0c014030a83d673fcfcacf0b))
* **release-tail:** stamp the predicted version before the container build ([#117](https://github.com/hyperi-io/hyperi-ci/issues/117)) ([5deb050](https://github.com/hyperi-io/hyperi-ci/commit/5deb050966d01f50efc104944feadbda452d5c2e))
* **release:** carry supplementary notes into the changelog and the GitHub release ([27dd32f](https://github.com/hyperi-io/hyperi-ci/commit/27dd32fd249c2c4123b7003d9a64bc45718dae40))
* **rust-ci:** honour build.rust.targets in the publish matrix and stop failing fast ([bee75da](https://github.com/hyperi-io/hyperi-ci/commit/bee75da53c381c2383dd090a62d4d015f5a105d6))
* **rust:** carry build.rust.features through the PGO release path ([4ae0d06](https://github.com/hyperi-io/hyperi-ci/commit/4ae0d06cf534938d8f9d7e937a043ae9acf30482)), closes [dfe-fetcher#124](https://github.com/hyperi-io/dfe-fetcher/issues/124) [#130](https://github.com/hyperi-io/hyperi-ci/issues/130)
* **security:** verify the apt.llvm.org key and keep inputs out of shell bodies ([6d4aa68](https://github.com/hyperi-io/hyperi-ci/commit/6d4aa6862cf537182e21d515f3ce1f8f126c2ba6))
* **tests:** restore PATH after the pgo tests and drop a dead ty directive ([60d37db](https://github.com/hyperi-io/hyperi-ci/commit/60d37dbff5c64a5a1f7f768c12723e691f6e63d5))
* **tests:** skip cargo enrichment tests without a working toolchain ([41fdbdc](https://github.com/hyperi-io/hyperi-ci/commit/41fdbdc2806633f59cd6b970cd8eb0ccbecb2199))


### Upgrade notes

- LLVM 23 is now the BOLT and lld default for every Rust release build.
  - No repo in the fleet pins an LLVM major, so the whole fleet moves together on its next release.
  - A BOLT failure degrades to PGO-only and the build still passes.
  - Check the first dfe-receiver release on this version for `.bolt` and `.text.hot` sections -- `docs/languages/rust-release-verification.md`, under Verification, has the commands.
- Developer machines are unaffected.
  - hyperi-developer's Rust role installs no apt LLVM, only cargo-llvm-cov and rustup's llvm-tools-preview.
  - Running PGO or BOLT locally is the one case that needs `bolt-23` and `lld-23` from apt.llvm.org.
- `skip-optimize` drops the optimisation stage for a single run.
  - `hyperi-ci update` picks up the CLI half.
  - A repo scaffolded before this release has no dispatch input in its ci.yml: copy the block out of a fresh `hyperi-ci init`, or set the `HYPERCI_SKIP_OPTIMIZE` repo variable.
- Four tool digests that an automated bump had left stale are corrected.
  - A Go quality job or an osv-scanner step that failed at install today is fixed by this release.
- Markdown is out of the `ruff format` gate, and a project's own `[tool.ruff] exclude` list is honoured again.
- Node 24 and Helm v4 land in this release, for the TypeScript workflow and the gitops templates.
- Four Python quality tools are pinned in this release.
- The two cargo enrichment tests skip when rustup has no toolchain, rather than failing on a box that has only cargo on PATH.

## [2.9.26](https://github.com/hyperi-io/hyperi-ci/compare/v2.9.25...v2.9.26) (2026-08-31)

### Bug Fixes

* **release:** uv is installed before the tagging steps, not after ([bfa1792](https://github.com/hyperi-io/hyperi-ci/commit/bfa1792402f759daab0389a362345160256ddb70))
* **rust-ci:** sibling-checkouts input clones repos beside the workspace for tests ([07f27aa](https://github.com/hyperi-io/hyperi-ci/commit/07f27aab68299c425ccc92251f4d79b4ba2a3216))
* **rust:** pick the test runner explicitly, and install nextest everywhere ([8ae69fa](https://github.com/hyperi-io/hyperi-ci/commit/8ae69fa78a71e15c1b7d414168428f323cf67069))

## [2.9.25](https://github.com/hyperi-io/hyperi-ci/compare/v2.9.24...v2.9.25) (2026-08-31)

### Bug Fixes

* **golang:** bump golangci-lint to v2.13.1 so it can read the Go 1.27 stdlib ([#113](https://github.com/hyperi-io/hyperi-ci/issues/113)) ([06b9fdb](https://github.com/hyperi-io/hyperi-ci/commit/06b9fdb00f3b16b65b3033c48f9edfd834550c6a)), closes [#6642](https://github.com/hyperi-io/hyperi-ci/issues/6642)
* **typescript:** a packageManager pin resolves through Corepack, not the global binary ([5546f9e](https://github.com/hyperi-io/hyperi-ci/commit/5546f9e48df0131e35e7e2418043554577b78792))

## [2.9.24](https://github.com/hyperi-io/hyperi-ci/compare/v2.9.23...v2.9.24) (2026-08-27)

### Bug Fixes

* **release:** let a bare dispatch run the pipeline without releasing ([#111](https://github.com/hyperi-io/hyperi-ci/issues/111)) ([#112](https://github.com/hyperi-io/hyperi-ci/issues/112)) ([027e40d](https://github.com/hyperi-io/hyperi-ci/commit/027e40d4e5e579aec10bbaaeba90963eb062ba3c)), closes [#105](https://github.com/hyperi-io/hyperi-ci/issues/105) [#105](https://github.com/hyperi-io/hyperi-ci/issues/105) [#96](https://github.com/hyperi-io/hyperi-ci/issues/96) [hyperi-infra#150](https://github.com/hyperi-io/hyperi-infra/issues/150) [#105](https://github.com/hyperi-io/hyperi-ci/issues/105)

## [2.9.23](https://github.com/hyperi-io/hyperi-ci/compare/v2.9.22...v2.9.23) (2026-08-26)

### Bug Fixes

* **deps:** read yarn.lock, so a yarn repo is audited ([#110](https://github.com/hyperi-io/hyperi-ci/issues/110)) ([d287312](https://github.com/hyperi-io/hyperi-ci/commit/d287312ec2fe30ba1ee4a6ac6793e776b4ba2795))

## [2.9.21](https://github.com/hyperi-io/hyperi-ci/compare/v2.9.20...v2.9.21) (2026-08-18)

### Bug Fixes

* **release:** drive the changelog-preset pin from versions.yaml ([88435a9](https://github.com/hyperi-io/hyperi-ci/commit/88435a98d32ce1b064b99863c9ca9fff66a83a52))

## [2.9.20](https://github.com/hyperi-io/hyperi-ci/compare/v2.9.19...v2.9.20) (2026-08-18)

## [2.9.19](https://github.com/hyperi-io/hyperi-ci/compare/v2.9.18...v2.9.19) (2026-08-05)

## [2.9.18](https://github.com/hyperi-io/hyperi-ci/compare/v2.9.17...v2.9.18) (2026-08-05)

## [2.9.17](https://github.com/hyperi-io/hyperi-ci/compare/v2.9.16...v2.9.17) (2026-08-05)

## [2.9.16](https://github.com/hyperi-io/hyperi-ci/compare/v2.9.15...v2.9.16) (2026-08-04)

## [2.9.15](https://github.com/hyperi-io/hyperi-ci/compare/v2.9.14...v2.9.15) (2026-08-04)

## [2.9.14](https://github.com/hyperi-io/hyperi-ci/compare/v2.9.13...v2.9.14) (2026-08-03)

## [2.9.13](https://github.com/hyperi-io/hyperi-ci/compare/v2.9.12...v2.9.13) (2026-08-02)

## [2.9.12](https://github.com/hyperi-io/hyperi-ci/compare/v2.9.11...v2.9.12) (2026-07-30)

## [2.9.11](https://github.com/hyperi-io/hyperi-ci/compare/v2.9.10...v2.9.11) (2026-07-30)

Nothing was written here between 2.3.10 and 2.9.11: `@semantic-release/git` was
dropped in May 2026 for tagging its own bot commit (issue #37), and nothing
replaced it until `hyperi-ci release-commit`. Those releases are on the GitHub
Releases page.

## [2.3.10](https://github.com/hyperi-io/hyperi-ci/compare/v2.3.9...v2.3.10) (2026-05-27)


### Bug Fixes

* **container:** tag image with Plan's predicted version (refs [#27](https://github.com/hyperi-io/hyperi-ci/issues/27)) ([3a6f33f](https://github.com/hyperi-io/hyperi-ci/commit/3a6f33f7cca223e0f95a2fdc92115781946e8292)), closes [#1](https://github.com/hyperi-io/hyperi-ci/issues/1)
* **quality:** osv-scanner malicious-package scan for Rust + TS ([109d8db](https://github.com/hyperi-io/hyperi-ci/commit/109d8db5f02a03fe56ee6700bbcff83ee2601d35)), closes [ossf/malicious-packages#1276](https://github.com/ossf/malicious-packages/issues/1276)
* **quality:** self-expiring + batch quality.ignore overrides ([7fe9f77](https://github.com/hyperi-io/hyperi-ci/commit/7fe9f772c46d2f6f25709ce813355097f46967cf))

## [2.3.9](https://github.com/hyperi-io/hyperi-ci/compare/v2.3.8...v2.3.9) (2026-05-21)


### Bug Fixes

* **quality:** add generic quality.ignore list, per-language translation ([618bedc](https://github.com/hyperi-io/hyperi-ci/commit/618bedc5c0859f3ba6feee7d4d9cd9756d06179f))

## [2.3.8](https://github.com/hyperi-io/hyperi-ci/compare/v2.3.7...v2.3.8) (2026-05-21)


### Bug Fixes

* **build:** drop redundant force-include of gitops_templates ([4061194](https://github.com/hyperi-io/hyperi-ci/commit/4061194696e51c77ca58fbaec09e35451e3754e5))

## [2.3.7](https://github.com/hyperi-io/hyperi-ci/compare/v2.3.6...v2.3.7) (2026-05-20)


### Bug Fixes

* **push:** stage auto-modified lockfiles into release-marker commit ([e5e1dd7](https://github.com/hyperi-io/hyperi-ci/commit/e5e1dd73d56350f4e25ea75e4f27ea718c7930c2))

## [2.3.6](https://github.com/hyperi-io/hyperi-ci/compare/v2.3.5...v2.3.6) (2026-05-20)


### Bug Fixes

* **init:** suppress false-positive semgrep importlib.resources warning ([382f7b9](https://github.com/hyperi-io/hyperi-ci/commit/382f7b913eb3428f5ad307a202b07d012d7ebf71))

## [2.3.5](https://github.com/hyperi-io/hyperi-ci/compare/v2.3.4...v2.3.5) (2026-05-20)


### Bug Fixes

* **deployment:** D-rule cleanup in topology + cli docstrings ([88fc7c9](https://github.com/hyperi-io/hyperi-ci/commit/88fc7c9bf2fd779d78b29d160c076a0dba23ed66))

## [2.3.4](https://github.com/hyperi-io/hyperi-ci/compare/v2.3.3...v2.3.4) (2026-05-20)


### Bug Fixes

* **init:** add module docstring + finalise Raises section formatting ([d7f7bb4](https://github.com/hyperi-io/hyperi-ci/commit/d7f7bb4f54bc0a06b7932508922e0a58be437d71))

## [2.3.3](https://github.com/hyperi-io/hyperi-ci/compare/v2.3.2...v2.3.3) (2026-05-20)


### Bug Fixes

* **cli:** add hyperi-ci init-topology subcommand ([599fb0c](https://github.com/hyperi-io/hyperi-ci/commit/599fb0cc5075a7c066e7c6c0ff8fbfbd4bd1bdef))
* **cli:** add hyperi-ci stitch subcommand ([38decd0](https://github.com/hyperi-io/hyperi-ci/commit/38decd0e155aca1846d59092d9127c3140a985c2))
* **deployment:** add ChartVersionResolver with semver range matching ([6a90869](https://github.com/hyperi-io/hyperi-ci/commit/6a9086929292375d7521dc86a0ada6f4888e2121))
* **deployment:** generate umbrella Chart.yaml with resolved deps ([e06a155](https://github.com/hyperi-io/hyperi-ci/commit/e06a155a1383cc7860c8dc586e5c287b5523de8a))
* **deployment:** implement full stitch (values, glue, helm dep update + lint) ([944ef28](https://github.com/hyperi-io/hyperi-ci/commit/944ef280b84cca9f4042ffc7287b9c238719031c))
* **deployment:** wire ORAS for OCI chart tag listing ([11069bf](https://github.com/hyperi-io/hyperi-ci/commit/11069bff3f8c6ef92eac1af702dd2248a6f678bf))
* **helm:** add topology-mode to helm stage (stitcher integration) ([ca532d3](https://github.com/hyperi-io/hyperi-ci/commit/ca532d32f65ffdaa55ebb4bc84d423e63657c75d))
* **init:** add gitops repo scaffolding templates ([1a3a519](https://github.com/hyperi-io/hyperi-ci/commit/1a3a519b72be300d9850dfddac067410f4f6a5ef))
* **init:** add init_gitops module + CLI subcommand ([67d08a2](https://github.com/hyperi-io/hyperi-ci/commit/67d08a234e61820cc65ba1380214bb38cac6b3d2))
* **init:** seed gitops docs with reference content ([79bab6b](https://github.com/hyperi-io/hyperi-ci/commit/79bab6b140735fade60a78cef014cdda20d0da31))

## [2.3.2](https://github.com/hyperi-io/hyperi-ci/compare/v2.3.1...v2.3.2) (2026-05-20)


### Bug Fixes

* **ci:** gate release channel on publish-target=both for new push-trigger path ([c25787b](https://github.com/hyperi-io/hyperi-ci/commit/c25787b38b726c2fe1fe9db843c9b2f5ce5b0dce))
* **deps:** bump hyperi-pylib floor to >=2.28.2 (topology subsystem) ([3026bcc](https://github.com/hyperi-io/hyperi-ci/commit/3026bcc3f5f1722cc958e9ce939d0d4fc9919ece))

## [2.3.1](https://github.com/hyperi-io/hyperi-ci/compare/v2.3.0...v2.3.1) (2026-05-20)


### Bug Fixes

* **ci:** add postgres services container to python-ci test job ([1d979fc](https://github.com/hyperi-io/hyperi-ci/commit/1d979fc0e2b633093a2b886ed40a8c4c1c307d70))
* **init:** generate CONTRIBUTING.md template explaining the two paths ([35bd157](https://github.com/hyperi-io/hyperi-ci/commit/35bd157f4ec780088d864a0422da161534a5be4b))

# [2.3.0](https://github.com/hyperi-io/hyperi-ci/compare/v2.2.3...v2.3.0) (2026-05-15)


### Bug Fixes

* docstring polish (D102/D105/D205/D401) on overlay framework ([249b525](https://github.com/hyperi-io/hyperi-ci/commit/249b525e724928f6fe4b70f88f6ad13c5fcff60b))
* ruff cleanups (D413, D401, N802, E741) on overlay framework files ([b276ef5](https://github.com/hyperi-io/hyperi-ci/commit/b276ef5afd16cc31b3c75e919725dcc98d262322))
* ruff format on overlay framework files ([78a84f5](https://github.com/hyperi-io/hyperi-ci/commit/78a84f5a3d8c985198e0136e8f2b7a51004674ce))
* **test:** make feat-gate tests env-independent (clear HYPERCI_ALLOW_FEAT) ([7262309](https://github.com/hyperi-io/hyperi-ci/commit/726230953c0002fa3ef5733386748b11008c211a))


### Features

* deployment-artefact overlay framework + helm/argocd stages ([ff63b37](https://github.com/hyperi-io/hyperi-ci/commit/ff63b375e587346ae0340af808b53dcbd47dca57))

## [2.2.3](https://github.com/hyperi-io/hyperi-ci/compare/v2.2.2...v2.2.3) (2026-05-13)


### Bug Fixes

* **deployment:** exclude self-name from tier detection ([f61921b](https://github.com/hyperi-io/hyperi-ci/commit/f61921b9b0dcfe36c3c1809b0bacbedee4c78386))
* **deps:** declare typer explicitly in runtime dependencies ([895a4a6](https://github.com/hyperi-io/hyperi-ci/commit/895a4a637e2f7f55bd74e2276ddb51f9184fc7cd))
* **deps:** remove editable pylib source override to unblock Dependabot graph ([a4f1b28](https://github.com/hyperi-io/hyperi-ci/commit/a4f1b28551758e0e1287bf931f60e52194076021))

## [2.2.2](https://github.com/hyperi-io/hyperi-ci/compare/v2.2.1...v2.2.2) (2026-05-13)


### Bug Fixes

* **config:** add project.status lifecycle field (information-only) ([a66a1a2](https://github.com/hyperi-io/hyperi-ci/commit/a66a1a23d911548078ebc62ba9995392ce9ec087))
* **dispatch:** log project.status as INFO with clarifier phrase, not WARN ([c9de7cd](https://github.com/hyperi-io/hyperi-ci/commit/c9de7cdcae47939b93a830987e59e13643516027))

## [2.2.1](https://github.com/hyperi-io/hyperi-ci/compare/v2.2.0...v2.2.1) (2026-05-08)


### Bug Fixes

* **init:** scaffold ci.yml with tag input on workflow_dispatch ([e6f7470](https://github.com/hyperi-io/hyperi-ci/commit/e6f7470c827ee8013db5ae2ed9b0af27c0226d93))
* **test:** align spike-channel allocator test with current jemalloc-everywhere policy ([9de19e4](https://github.com/hyperi-io/hyperi-ci/commit/9de19e4a3d897b44caf0c586f5548443c1b8015d))
* **watch:** accept --repo flag for cross-repo run watching ([378dea3](https://github.com/hyperi-io/hyperi-ci/commit/378dea37b86f7d3c3ca508233c57a9058ee28cdb))

# [2.2.0](https://github.com/hyperi-io/hyperi-ci/compare/v2.1.6...v2.2.0) (2026-05-08)


### Bug Fixes

* **ci:** rewrite go-ci.yml with plan-first KISS pattern ([4cd75e3](https://github.com/hyperi-io/hyperi-ci/commit/4cd75e3224e51be61a852bf6fd4f6521cb033f7c))
* **ci:** rewrite python-ci.yml with plan-first KISS pattern ([433e340](https://github.com/hyperi-io/hyperi-ci/commit/433e3407ada9366355ac3dec4f0209403e809fb4))
* **ci:** rewrite rust-ci.yml with plan-first KISS pattern ([c9899b6](https://github.com/hyperi-io/hyperi-ci/commit/c9899b605add9af239ddcb613a77d05c4c00d075))
* **ci:** rewrite ts-ci.yml with plan-first KISS pattern ([41e7009](https://github.com/hyperi-io/hyperi-ci/commit/41e70094e1a2305cce73fe4449727c4d9daf7f25))


### Features

* **actions:** add run-checks and run-build outputs to predict-version ([db2362a](https://github.com/hyperi-io/hyperi-ci/commit/db2362a1b2bfcbf7ed4ea366f64c1abb40957553))

## [2.1.6](https://github.com/hyperi-io/hyperi-ci/compare/v2.1.5...v2.1.6) (2026-05-07)


### Bug Fixes

* **container:** normalise manifest.user from string or dict ([7351d8d](https://github.com/hyperi-io/hyperi-ci/commit/7351d8d21c2b88084500655c7eb88d57964871de))

## [2.1.5](https://github.com/hyperi-io/hyperi-ci/compare/v2.1.4...v2.1.5) (2026-05-07)


### Bug Fixes

* **test:** drop test_run_invalid_target — every target now routes to GHCR ([f7d8241](https://github.com/hyperi-io/hyperi-ci/commit/f7d82411fbfb12a4609d6045c8aa99c3d60868d9))

## [2.1.4](https://github.com/hyperi-io/hyperi-ci/compare/v2.1.3...v2.1.4) (2026-05-07)


### Bug Fixes

* **publish:** remove JFrog publishing entirely ([b7615d1](https://github.com/hyperi-io/hyperi-ci/commit/b7615d1992b1f29d333e2760d2ce72f8eb1867de))

## [2.1.3](https://github.com/hyperi-io/hyperi-ci/compare/v2.1.2...v2.1.3) (2026-05-07)


### Bug Fixes

* **deployment+container:** workspace binary resolver + Ubuntu 24.04 useradd fix ([153fc19](https://github.com/hyperi-io/hyperi-ci/commit/153fc1980b67776ea524f71fdc9005093d74d36d))

## [2.1.2](https://github.com/hyperi-io/hyperi-ci/compare/v2.1.1...v2.1.2) (2026-05-06)


### Bug Fixes

* **deployment:** pick package-name binary not first [[bin]] for Tier 1 generate-artefacts ([0dda66b](https://github.com/hyperi-io/hyperi-ci/commit/0dda66bfce0e39bb8fd0c2a9097f25bf5eefefee))
* **quality:** ruff format test_stage.py ([b7eceb8](https://github.com/hyperi-io/hyperi-ci/commit/b7eceb8fb599dc6519cc3cd9c2447d4d5614b589))

## [2.1.1](https://github.com/hyperi-io/hyperi-ci/compare/v2.1.0...v2.1.1) (2026-05-06)


### Bug Fixes

* **commit-validation:** block feat: and BREAKING-CHANGE markers by default ([72b1648](https://github.com/hyperi-io/hyperi-ci/commit/72b16489483abb331892e2f7409b761db32905af))
* **push:** --allow-feat and --allow-breaking CLI flag aliases for env vars ([c52dfff](https://github.com/hyperi-io/hyperi-ci/commit/c52dfff87d0a7d58f5485a969b0d6d529a01c661))
* **quality:** ruff format commit_validation.py ([ffbbf1e](https://github.com/hyperi-io/hyperi-ci/commit/ffbbf1e0e71943611ec301c9e194401b158b14be))
* **quality:** ruff format test_commit_validation.py ([cfa8450](https://github.com/hyperi-io/hyperi-ci/commit/cfa8450c2f79f03afea2ad6df170c82c24589ad8))

# [2.1.0](https://github.com/hyperi-io/hyperi-ci/compare/v2.0.1...v2.1.0) (2026-05-06)


### Bug Fixes

* **ci:** exclude .claude/ symlinks from git archive (action zip downloads) ([32e4903](https://github.com/hyperi-io/hyperi-ci/commit/32e4903df272ca10ba20d2621a3551eac5583302))
* **push:** --bump-* writes VERSION so consumer paths-ignore can't skip CI ([1ed5ce5](https://github.com/hyperi-io/hyperi-ci/commit/1ed5ce54842e9a1577d62adca2826fb203412023))


### Features

* **push:** --bump-patch / --bump-minor flags for forced releases ([0390a96](https://github.com/hyperi-io/hyperi-ci/commit/0390a96edd46410413c29f8c692bada04ab1fede))

## [2.0.1](https://github.com/hyperi-io/hyperi-ci/compare/v2.0.0...v2.0.1) (2026-05-06)


### Bug Fixes

* **push:** allow --publish trailer amend on empty commits ([3324067](https://github.com/hyperi-io/hyperi-ci/commit/3324067efc70e8c371eb9b946ad1ae67452ce1dc))

# [2.0.0](https://github.com/hyperi-io/hyperi-ci/compare/v1.16.4...v2.0.0) (2026-05-06)


### Bug Fixes

* **quality:** ruff format push.py ([a85b7c3](https://github.com/hyperi-io/hyperi-ci/commit/a85b7c3159040ca8b55a3b45d3968dfb3923f658))
* **quality:** ruff import sort fix-up post v2.0 refactor ([c066630](https://github.com/hyperi-io/hyperi-ci/commit/c0666309a621d471b705d7e099fe893a8bb458d8))


### Features

* version-first single-run pipeline + tag-on-publish + FOSS-first defaults ([a90b826](https://github.com/hyperi-io/hyperi-ci/commit/a90b826bf06c1206f9280c74f66f1c94af64d843))


### BREAKING CHANGES

* tag-on-publish — git tags are now created only when an
artefact is published. Pre-existing tag history is unchanged; new tags
from this version forward follow the new contract.

The release flow is now single-run:

- `hyperi-ci push --publish` (canonical; `--release` kept as alias)
  amends the head commit with the `Publish: true` git trailer, then
  pushes.
- The CI run sees the trailer in setup, runs semantic-release in
  --dry-run to predict the next version, stamps it into Cargo.toml /
  VERSION / pyproject.toml / package.json BEFORE the build, then tags
  + publishes via the merged tag-and-publish job. One workflow, one
  tag, one publish.
- A push without `--publish` is validate-only: quality + test + build
  + container build (no push, no tag, no registry upload).
- `hyperi-ci publish vX.Y.Z` (canonical; `release vX.Y.Z` alias)
  covers retroactive workflow_dispatch on existing tags.

The previous "push triggers a tag, then dispatch a separate publish
run" two-build model is gone. Binaries now embed the correct
CARGO_PKG_VERSION on the first build instead of lagging by one release.

# Workflow refactor

Extracted shared paths to remove ~600 LOC of YAML duplication:

- `.github/actions/predict-version/action.yml` (composite): gate
  detection + semantic-release dry-run + version prediction. Hard-fails
  when `Publish: true` is set but no release-worthy commits exist
  since the last tag.
- `.github/workflows/_release-tail.yml` (reusable): shared `container`
  + `tag-and-publish` jobs. Called by all 4 language workflows.
- Each language workflow keeps only its own quality + test + setup +
  build (with version stamp). rust-ci.yml: 648 → 369 lines;
  python-ci.yml: 408 → 291; go-ci.yml: 307 → 294; ts-ci.yml: 386 → 292.

# FOSS-first defaults

Default `publish.target` flipped from `internal` (JFrog) to `oss`
(GHCR + GitHub Release + R2 + crates.io / PyPI / npm). The `internal`
and `both` targets keep working through the JFrog deprecation window
(4-6 weeks). docs/JFROG-MIGRATION.md flagged historical.

# Code reorganisation

- src/hyperi_ci/release.py + publish_binaries.py → publish/dispatch.py
  + publish/binaries.py inside the new publish/ package. Both old
  paths remain as deprecated back-compat shims that emit
  DeprecationWarning.
- src/hyperi_ci/languages/_build_common.py extracts duplicated helpers
  (human_size, generate_checksums) from rust/build.py and golang/build.py.
- StageRunFn protocol added to dispatch.py; missing-handler /
  non-callable `run` now raises TypeError instead of returning silently.

# Fail-silent → hard-fail conversions

- dispatch.stage_test no longer warn-and-skip when handler is missing.
- container/stage.py reads HYPERCI_PUBLISH_MODE env from setup output
  (replaces the legacy event-name guess); validate-only iff not in
  publish mode.
- Removed `|| true` masks on cargo install / golangci-lint install
  (silent absence would mask supply-chain risks).
- Removed `|| true` mask on semantic-release --dry-run (now captures
  exit code separately to distinguish "ran but no release" from
  "crashed").

# Dead code removal

- common.py: removed unused is_interactive, set_output, set_env,
  verify_publish.

# Dependency updates (Phase 1 of /deps review)

- hyperi-pylib: ==2.24.1 → [metrics]>=2.28.0 (4 versions behind;
  switch from exact to floor pin; add [metrics] extra to pull psutil
  since pylib's __init__.py eagerly imports its metrics module).
- pydantic: >=2.10 → >=2.13.
- packaging: >=24.0 → >=26.0.
- pytest-cov: >=7.0.0 → >=7.1.0.
- ruff: >=0.15.5 → >=0.15.12.
- pip-audit: clean (no known CVEs).

# Docs

Rewritten: README.md, STATE.md, docs/MIGRATION-GUIDE.md (with v1→v2
section). docs/JFROG-MIGRATION.md flagged historical.

# Tests

632 unit tests pass.

# Deferred follow-ups (chore: refactor commits)

- F4 split rust/build.py (1305 LOC) into rust/cross.py +
  rust/binary.py + rust/build.py.
- F6 reorganise CLI into typer sub-apps.
- F7 move init.py / migrate.py templates to a templates/ data dir.

These are pure cosmetic refactors with no behaviour change; landing
them separately keeps v2.0.0 focused on user-facing changes.

## [1.16.4](https://github.com/hyperi-io/hyperi-ci/compare/v1.16.3...v1.16.4) (2026-05-04)


### Bug Fixes

* **deployment:** resolve dist/<bin>-linux-arm64 on arm64 Build runner ([cd6c3fa](https://github.com/hyperi-io/hyperi-ci/commit/cd6c3fae6d8898f52a81e2700c67e61d62d8e5af))

## [1.16.3](https://github.com/hyperi-io/hyperi-ci/compare/v1.16.2...v1.16.3) (2026-05-04)


### Bug Fixes

* **ci:** pin setup-uv back to v7 — v8 has no sliding major tag yet ([5438925](https://github.com/hyperi-io/hyperi-ci/commit/54389259a081f781531b7f924641ff8a4a9ad602))
* **container:** move generate-artefacts to Build stage; fail-loud on missing artefacts ([5f7b8b9](https://github.com/hyperi-io/hyperi-ci/commit/5f7b8b996b18ae6dca7e3c8e8831f1b6102f4e6b))

## [1.16.2](https://github.com/hyperi-io/hyperi-ci/compare/v1.16.1...v1.16.2) (2026-05-03)


### Bug Fixes

* **container:** chmod +x downloaded binary before subprocess in contract mode ([f018c9c](https://github.com/hyperi-io/hyperi-ci/commit/f018c9cf3fd528588291b118f9aa1bcf69cfe078))

## [1.16.1](https://github.com/hyperi-io/hyperi-ci/compare/v1.16.0...v1.16.1) (2026-05-01)


### Bug Fixes

* **container:** rewrite bare 'COPY <app>' to use TARGETARCH for multi-arch builds ([8a7c2be](https://github.com/hyperi-io/hyperi-ci/commit/8a7c2be446867227f4c5193e7d328dc774c92f4d))

# [1.16.0](https://github.com/hyperi-io/hyperi-ci/compare/v1.15.0...v1.16.0) (2026-05-01)


### Features

* add 'generate' CI stage with three-tier producer dispatch ([b2ab78d](https://github.com/hyperi-io/hyperi-ci/commit/b2ab78d7f5b584c869f273d2c96185cdf5694d1f))

# [1.15.0](https://github.com/hyperi-io/hyperi-ci/compare/v1.14.0...v1.15.0) (2026-05-01)


### Features

* add hyperi-ci init-contract for Tier 3 onboarding ([5937ceb](https://github.com/hyperi-io/hyperi-ci/commit/5937ceb7276a35813bb0e97ff227c9d9347f30e2))

# [1.14.0](https://github.com/hyperi-io/hyperi-ci/compare/v1.13.4...v1.14.0) (2026-04-30)


### Features

* add hyperi-ci emit-artefacts subcommand (Tier 3 templater stub) ([7b077aa](https://github.com/hyperi-io/hyperi-ci/commit/7b077aa237633b5c06cdb95d2c37bdbf8d8f697b))

## [1.13.4](https://github.com/hyperi-io/hyperi-ci/compare/v1.13.3...v1.13.4) (2026-04-30)


### Bug Fixes

* add deployment registry cascade resolvers + tier detection ([7d727dc](https://github.com/hyperi-io/hyperi-ci/commit/7d727dc922e68ddd46321c14a3b4b835a92b1c14))

## [1.13.3](https://github.com/hyperi-io/hyperi-ci/compare/v1.13.2...v1.13.3) (2026-04-30)


### Bug Fixes

* add Pydantic deployment contract model + schema_version validator ([e83f2e1](https://github.com/hyperi-io/hyperi-ci/commit/e83f2e159fd04533747f3c521ab685a0d90aac70))

## [1.13.2](https://github.com/hyperi-io/hyperi-ci/compare/v1.13.1...v1.13.2) (2026-04-30)


### Bug Fixes

* **container:** constrain validate-only platforms to dist/ binaries available ([df04135](https://github.com/hyperi-io/hyperi-ci/commit/df041352b107fef3d43459e8efbfab72251f3cb7))

## [1.13.1](https://github.com/hyperi-io/hyperi-ci/compare/v1.13.0...v1.13.1) (2026-04-29)


### Bug Fixes

* **rust:** drop --lib flag on bin-only crates in clippy + feature_matrix ([cbbe65c](https://github.com/hyperi-io/hyperi-ci/commit/cbbe65c13f31c8b97e0d1b7f34a153e2475b5f90))

# [1.13.0](https://github.com/hyperi-io/hyperi-ci/compare/v1.12.2...v1.13.0) (2026-04-29)


### Features

* **container:** wire up real GHCR/JFrog publish — fix probe, drop registry: field, add 3-state enabled gate ([cc04033](https://github.com/hyperi-io/hyperi-ci/commit/cc0403360f759c2f702e9f6336cf2a9ce85fb258))

## [1.12.2](https://github.com/hyperi-io/hyperi-ci/compare/v1.12.1...v1.12.2) (2026-04-29)


### Bug Fixes

* **logs:** force UTF-8 with replacement on subprocess + stdout ([9ff03fb](https://github.com/hyperi-io/hyperi-ci/commit/9ff03fbae126402a731f5581417406df5a1e450d))
* unblock hyperi-ci check on the self-hosting repo ([407bda1](https://github.com/hyperi-io/hyperi-ci/commit/407bda13e81c9703f37d12a9f0d8b876b60d61a0))
* **watch:** saner default timeout + status-on-timeout + transient-failure tolerance ([5adf3e8](https://github.com/hyperi-io/hyperi-ci/commit/5adf3e832501e2c8226a14bc7be3e50d0851bc5c))

## [1.12.1](https://github.com/hyperi-io/hyperi-ci/compare/v1.12.0...v1.12.1) (2026-04-22)


### Bug Fixes

* **native_deps:** skip sudo when already root (runner image bake) ([3a61037](https://github.com/hyperi-io/hyperi-ci/commit/3a61037729e375a6b28b027a3bf45d008c9a071e))
* **tests:** pin _sudo_prefix to ["sudo"] in apt-repo idempotency tests ([378340e](https://github.com/hyperi-io/hyperi-ci/commit/378340e0f34a6166f77035dcd69262e829bad06e))

# [1.12.0](https://github.com/hyperi-io/hyperi-ci/compare/v1.11.2...v1.12.0) (2026-04-21)


### Bug Fixes

* **toolchains:** drop lldb-N from multi-version (python3-lldb-N conflicts) ([755f9ac](https://github.com/hyperi-io/hyperi-ci/commit/755f9ac0256b3f4766397418906e3455c6711784))


### Features

* **native_deps:** `bake: false` schema flag for install-on-demand entries ([6399c4b](https://github.com/hyperi-io/hyperi-ci/commit/6399c4ba1d2f74ddf24cd8184b5f46071db90918))
* **toolchains:** bake lldb/libc++/libomp/libunwind as default-version singleton ([02d418c](https://github.com/hyperi-io/hyperi-ci/commit/02d418c5528213dd7ef116a5aa64efafc08e59d2))

## [1.11.2](https://github.com/hyperi-io/hyperi-ci/compare/v1.11.1...v1.11.2) (2026-04-21)


### Bug Fixes

* **toolchains:** drop non-coinstallable libc++/libomp/libunwind dev packages ([fc103c6](https://github.com/hyperi-io/hyperi-ci/commit/fc103c640dbb37c7070db4b62623dd2dd373742f))

## [1.11.1](https://github.com/hyperi-io/hyperi-ci/compare/v1.11.0...v1.11.1) (2026-04-21)


### Bug Fixes

* **native_deps:** append apt sources instead of overwriting ([f3dad80](https://github.com/hyperi-io/hyperi-ci/commit/f3dad8002f0b565f1dceff7448a15120ca913d66))

# [1.11.0](https://github.com/hyperi-io/hyperi-ci/compare/v1.10.7...v1.11.0) (2026-04-21)


### Bug Fixes

* **native_deps:** tolerate missing lsb_release on macOS ([e701cd9](https://github.com/hyperi-io/hyperi-ci/commit/e701cd9fee2f491398f6ba70a4cef724168463de))
* **pgo:** disable strip for BOLT steps to avoid lld --strip-all/--emit-relocs conflict ([1a93cc1](https://github.com/hyperi-io/hyperi-ci/commit/1a93cc1b509fe79623838a481f209fc902b27489))


### Features

* **native_deps:** toolchains category, multi-version expansion, --all mode ([f0108cc](https://github.com/hyperi-io/hyperi-ci/commit/f0108cc4b38f56d1eac8c74d7ef1649f6949c008))

## [1.10.7](https://github.com/hyperi-io/hyperi-ci/compare/v1.10.6...v1.10.7) (2026-04-20)


### Bug Fixes

* install lld-NN and force lld as linker for BOLT steps ([af4dbe1](https://github.com/hyperi-io/hyperi-ci/commit/af4dbe12768d8fe78352d4ed9c42e20ce65094f1))

## [1.10.6](https://github.com/hyperi-io/hyperi-ci/compare/v1.10.5...v1.10.6) (2026-04-20)


### Bug Fixes

* alias javascript to typescript handler; gate TS tools on script/config presence ([a92bba7](https://github.com/hyperi-io/hyperi-ci/commit/a92bba79749ba29fdd51dadba814f14738e7a8ab))

## [1.10.5](https://github.com/hyperi-io/hyperi-ci/compare/v1.10.4...v1.10.5) (2026-04-20)


### Bug Fixes

* shim merge-fdata alongside llvm-bolt for cargo-pgo BOLT flow ([f6fcecf](https://github.com/hyperi-io/hyperi-ci/commit/f6fcecf8dbf7fc8305d40b32dbd6e3b6a294e5e0))

## [1.10.4](https://github.com/hyperi-io/hyperi-ci/compare/v1.10.3...v1.10.4) (2026-04-19)


### Bug Fixes

* **ci:** use GITHUB_TOKEN for GHCR login to enable first-push package creation ([e733377](https://github.com/hyperi-io/hyperi-ci/commit/e733377acd04ca7058a7a208b34627064b0e61e3))
* parameterize LLVM version, dedup pre-configured apt repos ([5ba0c4b](https://github.com/hyperi-io/hyperi-ci/commit/5ba0c4b4e544d805db19046c13820a3bc17896bd))

## [1.10.3](https://github.com/hyperi-io/hyperi-ci/compare/v1.10.2...v1.10.3) (2026-04-19)


### Bug Fixes

* pull bolt-21 from apt.llvm.org for latest BOLT upstream ([27ba197](https://github.com/hyperi-io/hyperi-ci/commit/27ba19778240eb97154b0ed6ce73421c30a020b2))

## [1.10.2](https://github.com/hyperi-io/hyperi-ci/compare/v1.10.1...v1.10.2) (2026-04-19)


### Bug Fixes

* install bolt-21 and shim versioned llvm-bolt onto PATH ([22755b7](https://github.com/hyperi-io/hyperi-ci/commit/22755b7134d0dde8ce8c644a43c485e7a21e2b72))

## [1.10.1](https://github.com/hyperi-io/hyperi-ci/compare/v1.10.0...v1.10.1) (2026-04-19)


### Bug Fixes

* **rust:** workload timeout = duration + 600s absolute grace ([3b006d7](https://github.com/hyperi-io/hyperi-ci/commit/3b006d701d9d42179da52a54b701509ff9d561b9))

# [1.10.0](https://github.com/hyperi-io/hyperi-ci/compare/v1.9.6...v1.10.0) (2026-04-19)


### Features

* **rust:** universal install of Tier 2 tooling (cargo-pgo + llvm-bolt) ([5a16224](https://github.com/hyperi-io/hyperi-ci/commit/5a1622405f339c73211b22bc1020d0633c6e38b5))

## [1.9.6](https://github.com/hyperi-io/hyperi-ci/compare/v1.9.5...v1.9.6) (2026-04-18)


### Bug Fixes

* **rust:** pass instrumented binary as first positional arg to workload ([b370576](https://github.com/hyperi-io/hyperi-ci/commit/b370576564fb329c5bce1db26c921422a6938c90))

## [1.9.5](https://github.com/hyperi-io/hyperi-ci/compare/v1.9.4...v1.9.5) (2026-04-18)


### Bug Fixes

* **rust:** cargo-pgo install PATH + plain-build fallback ([68ca536](https://github.com/hyperi-io/hyperi-ci/commit/68ca53652a9a4e000e327b5bb50c17d68641fff3))

## [1.9.4](https://github.com/hyperi-io/hyperi-ci/compare/v1.9.3...v1.9.4) (2026-04-18)


### Bug Fixes

* **rust:** drop publish.channel fallback in build channel resolver ([95b2a89](https://github.com/hyperi-io/hyperi-ci/commit/95b2a89e9044ba545a4385ff30a5e5742fca257b))

## [1.9.3](https://github.com/hyperi-io/hyperi-ci/compare/v1.9.2...v1.9.3) (2026-04-18)


### Bug Fixes

* **rust:** resolve build channel from release-dispatch signal ([37399da](https://github.com/hyperi-io/hyperi-ci/commit/37399da37898efb61588b28ea730c2dd4413a0cd))

## [1.9.2](https://github.com/hyperi-io/hyperi-ci/compare/v1.9.1...v1.9.2) (2026-04-17)


### Bug Fixes

* **rust:** skip feature-gated binaries in binary detection ([a55d6ef](https://github.com/hyperi-io/hyperi-ci/commit/a55d6efe04c67f9f048fcfadecdb6844ef3f993c))

## [1.9.1](https://github.com/hyperi-io/hyperi-ci/compare/v1.9.0...v1.9.1) (2026-04-17)


### Bug Fixes

* jemalloc allocator at every channel, add integration tests ([f94a1ef](https://github.com/hyperi-io/hyperi-ci/commit/f94a1ef679ea0345ba125dbe908b3684bd3b77bc))

# [1.9.0](https://github.com/hyperi-io/hyperi-ci/compare/v1.8.0...v1.9.0) (2026-04-16)


### Features

* channel-gated Rust release-track build optimisation ([754b308](https://github.com/hyperi-io/hyperi-ci/commit/754b30866c0615308458ff736d7cf8fc9f987245))

# [1.8.0](https://github.com/hyperi-io/hyperi-ci/compare/v1.7.0...v1.8.0) (2026-04-16)


### Bug Fixes

* format test_rust_quality.py with ruff ([b13349c](https://github.com/hyperi-io/hyperi-ci/commit/b13349c42a294a356765e838335cd622887b74ba))


### Features

* rustdoc compliance hint (non-blocking) in Rust quality stage ([1ec69fe](https://github.com/hyperi-io/hyperi-ci/commit/1ec69fe17f6b64d6cec6e1e7b9d484a4290737cd))

# [1.7.0](https://github.com/hyperi-io/hyperi-ci/compare/v1.6.3...v1.7.0) (2026-04-16)


### Features

* cargo hack feature_matrix check for Rust quality stage ([24c0be4](https://github.com/hyperi-io/hyperi-ci/commit/24c0be40c96d843dd43bbd31efc1eb23b476f0ac))

## [1.6.3](https://github.com/hyperi-io/hyperi-ci/compare/v1.6.2...v1.6.3) (2026-04-15)


### Bug Fixes

* add contents:read to container job permissions ([6b113b4](https://github.com/hyperi-io/hyperi-ci/commit/6b113b43bb112b2e7f23b582ef5eb5250d221d10))

## [1.6.2](https://github.com/hyperi-io/hyperi-ci/compare/v1.6.1...v1.6.2) (2026-04-15)


### Bug Fixes

* use vars context instead of secrets in workflow step if-conditions ([b267656](https://github.com/hyperi-io/hyperi-ci/commit/b2676561b94c1602fa1fd6b2fa07df72aec81185))

## [1.6.1](https://github.com/hyperi-io/hyperi-ci/compare/v1.6.0...v1.6.1) (2026-04-14)


### Bug Fixes

* update create-github-app-token from v2 to v3 in all workflows ([e9e1cf5](https://github.com/hyperi-io/hyperi-ci/commit/e9e1cf569b10226e27ac8825329705d508835bf4))

# [1.6.0](https://github.com/hyperi-io/hyperi-ci/compare/v1.5.0...v1.6.0) (2026-04-14)


### Bug Fixes

* CLI UX consistency + prefer-hyperi-ci hook + submodule update ([970ed97](https://github.com/hyperi-io/hyperi-ci/commit/970ed97e8fd3f94fcbee0b55d00c288bceb5daa6))
* support 'latest' as tag argument in hyperi-ci release ([f834620](https://github.com/hyperi-io/hyperi-ci/commit/f8346201541d756d7d5f4688f60ddfa0af8e5aef))


### Features

* add container build job to all CI workflows ([401765d](https://github.com/hyperi-io/hyperi-ci/commit/401765d1b6d69a164d99cfad50ecff46cf3783fd))
* add container manifest parser for rustlib deployment contracts ([08603ff](https://github.com/hyperi-io/hyperi-ci/commit/08603ff1b72f458c274d32be99c064425d8b5cbf))
* add container stage handler with dispatch integration ([f50fa1d](https://github.com/hyperi-io/hyperi-ci/commit/f50fa1d9e1e2c4953b0a129e8241aa15f39fa76b))
* add docker buildx build and push execution module ([9f30844](https://github.com/hyperi-io/hyperi-ci/commit/9f308448c96c017a5eef3d8a0aa74cce2f224f54))
* add Dockerfile composer for contract-driven container builds ([9e018ab](https://github.com/hyperi-io/hyperi-ci/commit/9e018abb301f8da73d3db64b61ac61aa6d5c7a08))
* add hyperi-ci push command with --release and --no-ci flags ([7ad8265](https://github.com/hyperi-io/hyperi-ci/commit/7ad826504ada1fd6e5a7a3027392d939add2d800))
* add OCI label generation for container builds ([bf0fa2b](https://github.com/hyperi-io/hyperi-ci/commit/bf0fa2b596d43cbf9f21b68f0ccb416aba26d8f7))
* add Python and Node Dockerfile templates for container builds ([4c4585c](https://github.com/hyperi-io/hyperi-ci/commit/4c4585cebdbfa81bdf39aa2ab407310c21f2e923))
* JFrog migration + container pipeline + issue [#14](https://github.com/hyperi-io/hyperi-ci/issues/14) fix ([94862c8](https://github.com/hyperi-io/hyperi-ci/commit/94862c8ca0a472a3892dedba035c17a95ad4eae2))

# [1.5.0](https://github.com/hyperi-io/hyperi-ci/compare/v1.4.10...v1.5.0) (2026-03-31)


### Features

* add AI/ML training restriction policy and crawler blocklist ([e93a364](https://github.com/hyperi-io/hyperi-ci/commit/e93a364861da15ce4db9116575758488c049a98d))

## [1.4.10](https://github.com/hyperi-io/hyperi-ci/compare/v1.4.9...v1.4.10) (2026-03-29)


### Bug Fixes

* pip-audit now scans project venv instead of system venv ([e151a81](https://github.com/hyperi-io/hyperi-ci/commit/e151a8104d369b665c5710afd9ef652a3856eab2))

## [1.4.9](https://github.com/hyperi-io/hyperi-ci/compare/v1.4.8...v1.4.9) (2026-03-27)


### Bug Fixes

* lint fixes and sccache dir creation in setup-rust-dev ([6a11704](https://github.com/hyperi-io/hyperi-ci/commit/6a117041767e83ce9cdc5a82e365269ed1697cb5))

## [1.4.8](https://github.com/hyperi-io/hyperi-ci/compare/v1.4.7...v1.4.8) (2026-03-27)


### Bug Fixes

* add mold and clang to rust native-deps, add build optimisation script ([5ac84a6](https://github.com/hyperi-io/hyperi-ci/commit/5ac84a6dd25f1dc2f7e70b5eb864cea8d62705bb))

## [1.4.7](https://github.com/hyperi-io/hyperi-ci/compare/v1.4.6...v1.4.7) (2026-03-27)


### Bug Fixes

* route renovate branches to lightweight runners ([cbe0275](https://github.com/hyperi-io/hyperi-ci/commit/cbe0275e9944250c3a7a417411bd01bee7077012))

## [1.4.6](https://github.com/hyperi-io/hyperi-ci/compare/v1.4.5...v1.4.6) (2026-03-27)


### Bug Fixes

* remove dead init-release command and module ([caa5110](https://github.com/hyperi-io/hyperi-ci/commit/caa5110eedee2429183714182d046ca5f513b440))

## [1.4.5](https://github.com/hyperi-io/hyperi-ci/compare/v1.4.4...v1.4.5) (2026-03-27)


### Bug Fixes

* rewrite README and CLAUDE.md for single versioning model ([68ec791](https://github.com/hyperi-io/hyperi-ci/commit/68ec791922ca11761501c85087876e31126afb89))

## [1.4.4](https://github.com/hyperi-io/hyperi-ci/compare/v1.4.3...v1.4.4) (2026-03-27)


### Bug Fixes

* always create GH Release on publish (not just for binary projects) ([9ae2536](https://github.com/hyperi-io/hyperi-ci/commit/9ae25365437aeef2c9f441a09e53b9e2109e6fff))

## [1.4.3](https://github.com/hyperi-io/hyperi-ci/compare/v1.4.2...v1.4.3) (2026-03-27)


### Bug Fixes

* add consumer project migration guide for single versioning ([79f531f](https://github.com/hyperi-io/hyperi-ci/commit/79f531f3698f32e2cdb756d2745cf2f808df42a9))
* update hyperi-ai submodule with CI standards and release skill ([089fd05](https://github.com/hyperi-io/hyperi-ci/commit/089fd05f34f9982e5411f1efd51c7b3a4dad6216))

# [1.2.0](https://github.com/hyperi-io/hyperi-ci/compare/v1.1.8...v1.2.0) (2026-03-26)


### Bug Fixes

* add --refresh to uvx for fresh PyPI resolution ([c24f711](https://github.com/hyperi-io/hyperi-ci/commit/c24f7112440a1d4ea7f9865df31ce547736b01a1))
* add auto-update gating logic ([f3255ec](https://github.com/hyperi-io/hyperi-ci/commit/f3255ec7e7fd43464f5b67fd4e3b210f8f8c6850))
* add check-commit CLI subcommand ([4646a82](https://github.com/hyperi-io/hyperi-ci/commit/4646a828330cf2d59cfde818605e2d17750a7e39))
* add commit message validation module with friendly rejections ([4b79d8e](https://github.com/hyperi-io/hyperi-ci/commit/4b79d8e7e839384593e6d5b1f96561eddce51c84))
* add install method detection and command building ([391f102](https://github.com/hyperi-io/hyperi-ci/commit/391f1022b7531e62d0fcd7acc7a454347a9ba0bf))
* add maybe_auto_update entry point ([8fdbd26](https://github.com/hyperi-io/hyperi-ci/commit/8fdbd2650aa656c4bcd5cb74a0bc1791e403ab29))
* add missing packaging dependency for upgrade module ([5ca9b96](https://github.com/hyperi-io/hyperi-ci/commit/5ca9b96b54955edfe3bb7c3b6f1616ce593597c5))
* add PT001, PT021, S106 to Python test_ignore defaults ([e04e541](https://github.com/hyperi-io/hyperi-ci/commit/e04e5413cdf31ce6797dcfa105e9ebe462d9034c))
* add publish.channel config with release default ([321fad7](https://github.com/hyperi-io/hyperi-ci/commit/321fad79aaa05a76911286a11d53bb509a827ba5))
* add PyPI version fetch with timeout ([49819f3](https://github.com/hyperi-io/hyperi-ci/commit/49819f3530efb0a105d55305f4c86e7f5210dcb3))
* add R2 binary publish to downloads.hyperi.io ([edce4b6](https://github.com/hyperi-io/hyperi-ci/commit/edce4b6e00866ef072fb2ce940e81a5cb0af81f2))
* add release command for tag-based publish dispatch ([ac46fdf](https://github.com/hyperi-io/hyperi-ci/commit/ac46fdfacc26f4449328a9aca4592ca96a6f8081))
* add release-merge reusable workflow for automated version conflict resolution ([7f63980](https://github.com/hyperi-io/hyperi-ci/commit/7f639802abb76cc7a0f6fa375b52f2e518c1a359))
* add ts package manager detection with importlib dispatcher ([8b0cc40](https://github.com/hyperi-io/hyperi-ci/commit/8b0cc400eb4ad9d32d1137b2d3f39c84b809e504))
* add upgrade command and auto-update to CLI ([4c5aed5](https://github.com/hyperi-io/hyperi-ci/commit/4c5aed57c1c8277978916872dc1fc6c3891a7833))
* add upgrade execution with permission error handling ([a872eb1](https://github.com/hyperi-io/hyperi-ci/commit/a872eb1f14ec2818df2d1f67181ad848efb92604))
* add upgrade module with PyPI version parsing ([143a9c0](https://github.com/hyperi-io/hyperi-ci/commit/143a9c08672bf3c2149fb147df3a62bd4f04ac37))
* bytes/text mismatch in _rlib_has_wrong_arch ([2985c1a](https://github.com/hyperi-io/hyperi-ci/commit/2985c1aee9719c3f6b0ad845069d4d07645a5749))
* channel-aware GH Release creation and R2 paths ([c22011a](https://github.com/hyperi-io/hyperi-ci/commit/c22011ad0f401e9df917e705f96374d769a5a144))
* clean R2 latest/ directory before upload ([c607b4a](https://github.com/hyperi-io/hyperi-ci/commit/c607b4a29742629a60af84a84e0b1c434505063b))
* default bandit to disabled, superseded by ruff S rules ([4688d87](https://github.com/hyperi-io/hyperi-ci/commit/4688d87057011fee0f107c776405482627ad0804))
* dispatch-triggered publish for self-hosting workflow ([b36dc22](https://github.com/hyperi-io/hyperi-ci/commit/b36dc220dd816cc50c873656d284167da26a9a4a))
* dispatch-triggered publish, remove release branch from python workflow ([29bf8c6](https://github.com/hyperi-io/hyperi-ci/commit/29bf8c6996ca584e44b301c5536719731a8ad779))
* dispatch-triggered publish, remove release branch from rust workflow ([cde8071](https://github.com/hyperi-io/hyperi-ci/commit/cde8071e9664e1368a4cd4372afa8acaf727c03a))
* drop version from binary filenames, fix version detection ([cf8e086](https://github.com/hyperi-io/hyperi-ci/commit/cf8e086b3a6b00d1e7178214427e513f63854caf)), closes [hyperi-io/dfe-receiver#6](https://github.com/hyperi-io/dfe-receiver/issues/6)
* ensure pm available in all ts handlers ([8f29ce3](https://github.com/hyperi-io/hyperi-ci/commit/8f29ce3bea021930ea8ce3abd344709d018f22fa))
* fallback npm install with user prefix for ARC runners ([1e06d47](https://github.com/hyperi-io/hyperi-ci/commit/1e06d47b74011f0a1b6c1feff94e48eed43d7672))
* gate registry publish on release channel only ([60f1a40](https://github.com/hyperi-io/hyperi-ci/commit/60f1a4025e83c409365fb38f7ece7d3bd2b4243f))
* generate commit-msg hook in init command ([7d0b85a](https://github.com/hyperi-io/hyperi-ci/commit/7d0b85a6a26f5f14924a9ea62e1b7696afbaef3a))
* generic binary publish to GitHub Releases ([05b21fc](https://github.com/hyperi-io/hyperi-ci/commit/05b21fcf1d8cfbf7fd622c59eed80d907a46943a))
* install PM via npm when corepack unavailable ([ecf852e](https://github.com/hyperi-io/hyperi-ci/commit/ecf852ec139238134ca09fc090dd4c48aba45cc6))
* make corepack enable non-fatal for ARC runners ([c96cdd0](https://github.com/hyperi-io/hyperi-ci/commit/c96cdd000a0c7c7f86fc52a47207c57b1ba20202))
* move plugin repos to deprecated in STATE.md ([51664f7](https://github.com/hyperi-io/hyperi-ci/commit/51664f7f56d09d1e60e7e36c3147476bc8123bb3))
* port commit-types SSOT from old CI ([306ce53](https://github.com/hyperi-io/hyperi-ci/commit/306ce537dec6a7aa872743933c65a984ecba3375))
* preserve yaml formatting in init-release ([d89576c](https://github.com/hyperi-io/hyperi-ci/commit/d89576c45d635dae99a0d01d611ad775ecd0d0b6))
* remove dead release-merge.yml, fix capture bug, update docs ([3a69312](https://github.com/hyperi-io/hyperi-ci/commit/3a69312eae9c256141ea9dfc87c68443014c5232))
* remove release-merge command (release branch eliminated) ([94b1cbc](https://github.com/hyperi-io/hyperi-ci/commit/94b1cbc49a670a3cdf452bcb7e41dba6e2a0158f))
* replace interrogate with ruff D rules for docstring checks ([20002e6](https://github.com/hyperi-io/hyperi-ci/commit/20002e60f144c93cd878d7f9b4e3168f932777fc))
* resolve manifest conflicts by merging content, not replacing ([695846d](https://github.com/hyperi-io/hyperi-ci/commit/695846dd5e5a816e354cbcde1fe90902fa9a1891))
* resolve ruff import sort and unused import errors ([ae7628f](https://github.com/hyperi-io/hyperi-ci/commit/ae7628feb45c58f5165470f3de1a9483b1685e4a))
* sanitize branch names with slashes in build artifact paths ([5cb4cc9](https://github.com/hyperi-io/hyperi-ci/commit/5cb4cc991f740eeb141e9f55c59e2c57388b7a7b))
* set 80% coverage default, add ruff github annotations ([558f76f](https://github.com/hyperi-io/hyperi-ci/commit/558f76f5aea63a48f3b9b5506d9b499ba5d68c93))
* set packaged defaults binaries destination to r2-binaries ([716d224](https://github.com/hyperi-io/hyperi-ci/commit/716d224b3233afe11ffeda86f06593ba84b8a0c6))
* single versioning on main, remove release branch and github plugin ([eeda102](https://github.com/hyperi-io/hyperi-ci/commit/eeda1029924e7ea7075bbe3dfe3dede54bde86eb))
* skip jfrog binary publish when credentials missing ([61bd1d9](https://github.com/hyperi-io/hyperi-ci/commit/61bd1d99c025c6252daa3a4e81133c9c4163ab16))
* two-branch release for self-hosting CI, fix hook symlink ([c88a2a3](https://github.com/hyperi-io/hyperi-ci/commit/c88a2a3d547cff62d9040b5701ed7f45f38acb19))
* update init template for single versioning and full commit types ([870f90e](https://github.com/hyperi-io/hyperi-ci/commit/870f90e6003f47a19e66494d48498e1e2bba02d0))
* update release skill for dispatch-triggered publish workflow ([1692b67](https://github.com/hyperi-io/hyperi-ci/commit/1692b673e91415e0abca95a1bdd91bdceabe1f8c))
* use corepack --install-directory for permission-restricted runners ([6aa37e4](https://github.com/hyperi-io/hyperi-ci/commit/6aa37e493fac5f96fffff4326667e9f63b1e0776))
* wire commit validation into quality stage ([8655663](https://github.com/hyperi-io/hyperi-ci/commit/8655663bad4ce30367acef402ce514b8b29fc440))


### Features

* add alpha/beta release channels to init-release and release-merge ([8da6206](https://github.com/hyperi-io/hyperi-ci/commit/8da62068acf5543a6060b9d9793a428969c2bc4c))
* add release-merge CLI command with auto conflict resolution ([1bb04fd](https://github.com/hyperi-io/hyperi-ci/commit/1bb04fd5364fdcedb138b2268102e75846ed1532))
* add two-tier quality config and shared helper ([808e014](https://github.com/hyperi-io/hyperi-ci/commit/808e01416bf60abdcab9df1c988435cfd38490cf))
* split Python ruff check into production/test passes ([fc413fa](https://github.com/hyperi-io/hyperi-ci/commit/fc413fa8226748bf7374b3b660a1f133d1ab3895))
* split Rust/Go/TypeScript quality into production/test passes ([dafe5a4](https://github.com/hyperi-io/hyperi-ci/commit/dafe5a4a5ca21d9fccd8e94ff8a77197c124822b))

# [1.2.0-dev.9](https://github.com/hyperi-io/hyperi-ci/compare/v1.2.0-dev.8...v1.2.0-dev.9) (2026-03-24)


### Bug Fixes

* resolve manifest conflicts by merging content, not replacing ([695846d](https://github.com/hyperi-io/hyperi-ci/commit/695846dd5e5a816e354cbcde1fe90902fa9a1891))

# [1.2.0-dev.8](https://github.com/hyperi-io/hyperi-ci/compare/v1.2.0-dev.7...v1.2.0-dev.8) (2026-03-23)


### Bug Fixes

* add PT001, PT021, S106 to Python test_ignore defaults ([e04e541](https://github.com/hyperi-io/hyperi-ci/commit/e04e5413cdf31ce6797dcfa105e9ebe462d9034c))

# [1.2.0-dev.7](https://github.com/hyperi-io/hyperi-ci/compare/v1.2.0-dev.6...v1.2.0-dev.7) (2026-03-22)


### Bug Fixes

* resolve ruff import sort and unused import errors ([ae7628f](https://github.com/hyperi-io/hyperi-ci/commit/ae7628feb45c58f5165470f3de1a9483b1685e4a))


### Features

* add two-tier quality config and shared helper ([808e014](https://github.com/hyperi-io/hyperi-ci/commit/808e01416bf60abdcab9df1c988435cfd38490cf))
* split Python ruff check into production/test passes ([fc413fa](https://github.com/hyperi-io/hyperi-ci/commit/fc413fa8226748bf7374b3b660a1f133d1ab3895))
* split Rust/Go/TypeScript quality into production/test passes ([dafe5a4](https://github.com/hyperi-io/hyperi-ci/commit/dafe5a4a5ca21d9fccd8e94ff8a77197c124822b))

# [1.2.0-dev.6](https://github.com/hyperi-io/hyperi-ci/compare/v1.2.0-dev.5...v1.2.0-dev.6) (2026-03-21)


### Bug Fixes

* set 80% coverage default, add ruff github annotations ([558f76f](https://github.com/hyperi-io/hyperi-ci/commit/558f76f5aea63a48f3b9b5506d9b499ba5d68c93))

# [1.2.0-dev.5](https://github.com/hyperi-io/hyperi-ci/compare/v1.2.0-dev.4...v1.2.0-dev.5) (2026-03-21)


### Bug Fixes

* default bandit to disabled, superseded by ruff S rules ([4688d87](https://github.com/hyperi-io/hyperi-ci/commit/4688d87057011fee0f107c776405482627ad0804))

# [1.2.0-dev.4](https://github.com/hyperi-io/hyperi-ci/compare/v1.2.0-dev.3...v1.2.0-dev.4) (2026-03-21)


### Bug Fixes

* replace interrogate with ruff D rules for docstring checks ([20002e6](https://github.com/hyperi-io/hyperi-ci/commit/20002e60f144c93cd878d7f9b4e3168f932777fc))

# [1.2.0-dev.3](https://github.com/hyperi-io/hyperi-ci/compare/v1.2.0-dev.2...v1.2.0-dev.3) (2026-03-21)


### Features

* add alpha/beta release channels to init-release and release-merge ([8da6206](https://github.com/hyperi-io/hyperi-ci/commit/8da62068acf5543a6060b9d9793a428969c2bc4c))

# [1.2.0-dev.2](https://github.com/hyperi-io/hyperi-ci/compare/v1.2.0-dev.1...v1.2.0-dev.2) (2026-03-20)


### Bug Fixes

* remove dead release-merge.yml, fix capture bug, update docs ([3a69312](https://github.com/hyperi-io/hyperi-ci/commit/3a69312eae9c256141ea9dfc87c68443014c5232))

# [1.2.0-dev.1](https://github.com/hyperi-io/hyperi-ci/compare/v1.1.9-dev.21...v1.2.0-dev.1) (2026-03-20)


### Features

* add release-merge CLI command with auto conflict resolution ([1bb04fd](https://github.com/hyperi-io/hyperi-ci/commit/1bb04fd5364fdcedb138b2268102e75846ed1532))

## [1.1.9-dev.21](https://github.com/hyperi-io/hyperi-ci/compare/v1.1.9-dev.20...v1.1.9-dev.21) (2026-03-20)


### Bug Fixes

* add release-merge reusable workflow for automated version conflict resolution ([7f63980](https://github.com/hyperi-io/hyperi-ci/commit/7f639802abb76cc7a0f6fa375b52f2e518c1a359))

## [1.1.9-dev.20](https://github.com/hyperi-io/hyperi-ci/compare/v1.1.9-dev.19...v1.1.9-dev.20) (2026-03-19)


### Bug Fixes

* clean R2 latest/ directory before upload ([c607b4a](https://github.com/hyperi-io/hyperi-ci/commit/c607b4a29742629a60af84a84e0b1c434505063b))

## [1.1.9-dev.19](https://github.com/hyperi-io/hyperi-ci/compare/v1.1.9-dev.18...v1.1.9-dev.19) (2026-03-18)


### Bug Fixes

* add missing packaging dependency for upgrade module ([5ca9b96](https://github.com/hyperi-io/hyperi-ci/commit/5ca9b96b54955edfe3bb7c3b6f1616ce593597c5))

## [1.1.9-dev.18](https://github.com/hyperi-io/hyperi-ci/compare/v1.1.9-dev.17...v1.1.9-dev.18) (2026-03-18)


### Bug Fixes

* drop version from binary filenames, fix version detection ([cf8e086](https://github.com/hyperi-io/hyperi-ci/commit/cf8e086b3a6b00d1e7178214427e513f63854caf)), closes [hyperi-io/dfe-receiver#6](https://github.com/hyperi-io/dfe-receiver/issues/6)

## [1.1.9-dev.17](https://github.com/hyperi-io/hyperi-ci/compare/v1.1.9-dev.16...v1.1.9-dev.17) (2026-03-17)


### Bug Fixes

* add auto-update gating logic ([f3255ec](https://github.com/hyperi-io/hyperi-ci/commit/f3255ec7e7fd43464f5b67fd4e3b210f8f8c6850))
* add install method detection and command building ([391f102](https://github.com/hyperi-io/hyperi-ci/commit/391f1022b7531e62d0fcd7acc7a454347a9ba0bf))
* add maybe_auto_update entry point ([8fdbd26](https://github.com/hyperi-io/hyperi-ci/commit/8fdbd2650aa656c4bcd5cb74a0bc1791e403ab29))
* add PyPI version fetch with timeout ([49819f3](https://github.com/hyperi-io/hyperi-ci/commit/49819f3530efb0a105d55305f4c86e7f5210dcb3))
* add upgrade command and auto-update to CLI ([4c5aed5](https://github.com/hyperi-io/hyperi-ci/commit/4c5aed57c1c8277978916872dc1fc6c3891a7833))
* add upgrade execution with permission error handling ([a872eb1](https://github.com/hyperi-io/hyperi-ci/commit/a872eb1f14ec2818df2d1f67181ad848efb92604))
* add upgrade module with PyPI version parsing ([143a9c0](https://github.com/hyperi-io/hyperi-ci/commit/143a9c08672bf3c2149fb147df3a62bd4f04ac37))

## [1.1.9-dev.16](https://github.com/hyperi-io/hyperi-ci/compare/v1.1.9-dev.15...v1.1.9-dev.16) (2026-03-16)


### Bug Fixes

* sanitize branch names with slashes in build artifact paths ([5cb4cc9](https://github.com/hyperi-io/hyperi-ci/commit/5cb4cc991f740eeb141e9f55c59e2c57388b7a7b))

## [1.1.9-dev.15](https://github.com/hyperi-io/hyperi-ci/compare/v1.1.9-dev.14...v1.1.9-dev.15) (2026-03-16)


### Bug Fixes

* move plugin repos to deprecated in STATE.md ([51664f7](https://github.com/hyperi-io/hyperi-ci/commit/51664f7f56d09d1e60e7e36c3147476bc8123bb3))

## [1.1.9-dev.14](https://github.com/hyperi-io/hyperi-ci/compare/v1.1.9-dev.13...v1.1.9-dev.14) (2026-03-16)


### Bug Fixes

* set packaged defaults binaries destination to r2-binaries ([716d224](https://github.com/hyperi-io/hyperi-ci/commit/716d224b3233afe11ffeda86f06593ba84b8a0c6))

## [1.1.9-dev.13](https://github.com/hyperi-io/hyperi-ci/compare/v1.1.9-dev.12...v1.1.9-dev.13) (2026-03-13)


### Bug Fixes

* add R2 binary publish to downloads.hyperi.io ([edce4b6](https://github.com/hyperi-io/hyperi-ci/commit/edce4b6e00866ef072fb2ce940e81a5cb0af81f2))

## [1.1.9-dev.12](https://github.com/hyperi-io/hyperi-ci/compare/v1.1.9-dev.11...v1.1.9-dev.12) (2026-03-13)


### Bug Fixes

* skip jfrog binary publish when credentials missing ([61bd1d9](https://github.com/hyperi-io/hyperi-ci/commit/61bd1d99c025c6252daa3a4e81133c9c4163ab16))

## [1.1.9-dev.11](https://github.com/hyperi-io/hyperi-ci/compare/v1.1.9-dev.10...v1.1.9-dev.11) (2026-03-12)


### Bug Fixes

* generic binary publish to GitHub Releases ([05b21fc](https://github.com/hyperi-io/hyperi-ci/commit/05b21fcf1d8cfbf7fd622c59eed80d907a46943a))

## [1.1.9-dev.10](https://github.com/hyperi-io/hyperi-ci/compare/v1.1.9-dev.9...v1.1.9-dev.10) (2026-03-12)


### Bug Fixes

* ensure pm available in all ts handlers ([8f29ce3](https://github.com/hyperi-io/hyperi-ci/commit/8f29ce3bea021930ea8ce3abd344709d018f22fa))

## [1.1.9-dev.9](https://github.com/hyperi-io/hyperi-ci/compare/v1.1.9-dev.8...v1.1.9-dev.9) (2026-03-12)


### Bug Fixes

* use corepack --install-directory for permission-restricted runners ([6aa37e4](https://github.com/hyperi-io/hyperi-ci/commit/6aa37e493fac5f96fffff4326667e9f63b1e0776))

## [1.1.9-dev.8](https://github.com/hyperi-io/hyperi-ci/compare/v1.1.9-dev.7...v1.1.9-dev.8) (2026-03-12)


### Bug Fixes

* add --refresh to uvx for fresh PyPI resolution ([c24f711](https://github.com/hyperi-io/hyperi-ci/commit/c24f7112440a1d4ea7f9865df31ce547736b01a1))

## [1.1.9-dev.7](https://github.com/hyperi-io/hyperi-ci/compare/v1.1.9-dev.6...v1.1.9-dev.7) (2026-03-12)


### Bug Fixes

* fallback npm install with user prefix for ARC runners ([1e06d47](https://github.com/hyperi-io/hyperi-ci/commit/1e06d47b74011f0a1b6c1feff94e48eed43d7672))

## [1.1.9-dev.6](https://github.com/hyperi-io/hyperi-ci/compare/v1.1.9-dev.5...v1.1.9-dev.6) (2026-03-12)


### Bug Fixes

* install PM via npm when corepack unavailable ([ecf852e](https://github.com/hyperi-io/hyperi-ci/commit/ecf852ec139238134ca09fc090dd4c48aba45cc6))

## [1.1.9-dev.5](https://github.com/hyperi-io/hyperi-ci/compare/v1.1.9-dev.4...v1.1.9-dev.5) (2026-03-12)


### Bug Fixes

* make corepack enable non-fatal for ARC runners ([c96cdd0](https://github.com/hyperi-io/hyperi-ci/commit/c96cdd000a0c7c7f86fc52a47207c57b1ba20202))

## [1.1.9-dev.4](https://github.com/hyperi-io/hyperi-ci/compare/v1.1.9-dev.3...v1.1.9-dev.4) (2026-03-12)


### Bug Fixes

* add ts package manager detection with importlib dispatcher ([8b0cc40](https://github.com/hyperi-io/hyperi-ci/commit/8b0cc400eb4ad9d32d1137b2d3f39c84b809e504))

## [1.1.9-dev.3](https://github.com/hyperi-io/hyperi-ci/compare/v1.1.9-dev.2...v1.1.9-dev.3) (2026-03-12)


### Bug Fixes

* bytes/text mismatch in _rlib_has_wrong_arch ([2985c1a](https://github.com/hyperi-io/hyperi-ci/commit/2985c1aee9719c3f6b0ad845069d4d07645a5749))

## [1.1.9-dev.2](https://github.com/hyperi-io/hyperi-ci/compare/v1.1.9-dev.1...v1.1.9-dev.2) (2026-03-12)


### Bug Fixes

* preserve yaml formatting in init-release ([d89576c](https://github.com/hyperi-io/hyperi-ci/commit/d89576c45d635dae99a0d01d611ad775ecd0d0b6))

## [1.1.9-dev.1](https://github.com/hyperi-io/hyperi-ci/compare/v1.1.8...v1.1.9-dev.1) (2026-03-12)


### Bug Fixes

* two-branch release for self-hosting CI, fix hook symlink ([c88a2a3](https://github.com/hyperi-io/hyperi-ci/commit/c88a2a3d547cff62d9040b5701ed7f45f38acb19))

## [1.1.8](https://github.com/hyperi-io/hyperi-ci/compare/v1.1.7...v1.1.8) (2026-03-12)


### Bug Fixes

* add init-release command for release branch setup ([019118a](https://github.com/hyperi-io/hyperi-ci/commit/019118ad7b05b8e5875bbea3df3d70913078c74d))
* pre-commit hook enforces action version SSOT ([39a8bb9](https://github.com/hyperi-io/hyperi-ci/commit/39a8bb9a696da119da449262833a8b01367afb7d))
* split-runner build matrix and release channels ([c752184](https://github.com/hyperi-io/hyperi-ci/commit/c752184fa19faae4b3e5268b23b022d52f7c2760))
* update upload-artifact v4 to v7, add to SSOT ([01b1f3a](https://github.com/hyperi-io/hyperi-ci/commit/01b1f3aa0cb61f0066ee49431e47a316959c2fd5))

## [1.1.7](https://github.com/hyperi-io/hyperi-ci/compare/v1.1.6...v1.1.7) (2026-03-12)


### Bug Fixes

* include zlib in cross-sysroot dependency resolution ([a3ff8c3](https://github.com/hyperi-io/hyperi-ci/commit/a3ff8c33edca3ab0e1b0fdebbac13700f7bbc748))

## [1.1.6](https://github.com/hyperi-io/hyperi-ci/compare/v1.1.5...v1.1.6) (2026-03-12)


### Bug Fixes

* force apt-get update after widening custom repos for cross arch ([597e51b](https://github.com/hyperi-io/hyperi-ci/commit/597e51b08f46c4b7fd1d762a674e91e1cce42469))

## [1.1.5](https://github.com/hyperi-io/hyperi-ci/compare/v1.1.4...v1.1.5) (2026-03-12)


### Bug Fixes

* widen custom APT repos for cross-arch sysroot ([3e02629](https://github.com/hyperi-io/hyperi-ci/commit/3e02629c77c974935627ec12d894646eac5bbcfe))

## [1.1.4](https://github.com/hyperi-io/hyperi-ci/compare/v1.1.3...v1.1.4) (2026-03-11)


### Bug Fixes

* add dpkg min version check for native deps ([e21b6d6](https://github.com/hyperi-io/hyperi-ci/commit/e21b6d6ef460c4e2e433a9484aeafe1574e4409a))

## [1.1.3](https://github.com/hyperi-io/hyperi-ci/compare/v1.1.2...v1.1.3) (2026-03-11)


### Bug Fixes

* expand rust native deps and fix arm64 arch detection ([58e308e](https://github.com/hyperi-io/hyperi-ci/commit/58e308e3186245362b411db0f0f04163ace1587b))

## [1.1.2](https://github.com/hyperi-io/hyperi-ci/compare/v1.1.1...v1.1.2) (2026-03-11)


### Bug Fixes

* add apt repo support for latest native deps ([8236868](https://github.com/hyperi-io/hyperi-ci/commit/8236868bbdd633f2b603b6feedd63a29afda66ed))

## [1.1.1](https://github.com/hyperi-io/hyperi-ci/compare/v1.1.0...v1.1.1) (2026-03-11)


### Bug Fixes

* run clippy and tests per feature set, not unioned ([c25b50a](https://github.com/hyperi-io/hyperi-ci/commit/c25b50a5f186cd38e05c810f694ec8f3439717b2))

# [1.1.0](https://github.com/hyperi-io/hyperi-ci/compare/v1.0.49...v1.1.0) (2026-03-11)


### Features

* add check command for local pre-push validation ([435d1ea](https://github.com/hyperi-io/hyperi-ci/commit/435d1eab3f6d77f5baeacc6cbfd28c889027d648))

## [1.0.49](https://github.com/hyperi-io/hyperi-ci/compare/v1.0.48...v1.0.49) (2026-03-10)


### Bug Fixes

* skip cargo package verify on publish runner to avoid protoc requirement ([e760d74](https://github.com/hyperi-io/hyperi-ci/commit/e760d7403342e279c906f184ee556310626961f8))

## [1.0.48](https://github.com/hyperi-io/hyperi-ci/compare/v1.0.47...v1.0.48) (2026-03-10)


### Bug Fixes

* detect all -sys crates for stale cross-compiled rlib cleanup ([6e2c406](https://github.com/hyperi-io/hyperi-ci/commit/6e2c406f0ef24f4bed34e5fbaa6f61b9a3c023bc))

## [1.0.47](https://github.com/hyperi-io/hyperi-ci/compare/v1.0.46...v1.0.47) (2026-03-10)


### Bug Fixes

* set CC/CXX/AR for configure-based sys crate cross-compilation ([e3a3caa](https://github.com/hyperi-io/hyperi-ci/commit/e3a3caa2773a5b389f4f664c5248e2913fa80708))

## [1.0.46](https://github.com/hyperi-io/hyperi-ci/compare/v1.0.45...v1.0.46) (2026-03-10)


### Bug Fixes

* detect and clean stale cmake -sys rlibs before cross builds ([effd85d](https://github.com/hyperi-io/hyperi-ci/commit/effd85d4633b71c9a24c45c55e0aa2abc64d0230))

## [1.0.45](https://github.com/hyperi-io/hyperi-ci/compare/v1.0.44...v1.0.45) (2026-03-10)


### Bug Fixes

* clear cmake caches before cross-compilation to prevent stale x86_64 artifacts ([ee93de9](https://github.com/hyperi-io/hyperi-ci/commit/ee93de95463b8dea43e746f575041d9b65d932da))

## [1.0.44](https://github.com/hyperi-io/hyperi-ci/compare/v1.0.43...v1.0.44) (2026-03-10)


### Bug Fixes

* use plain CC (not wrapper) and set CMAKE_C_COMPILER for cross builds ([22e1180](https://github.com/hyperi-io/hyperi-ci/commit/22e1180fe9797389ff7856c939218f5b2d7ff342))

## [1.0.43](https://github.com/hyperi-io/hyperi-ci/compare/v1.0.42...v1.0.43) (2026-03-10)


### Bug Fixes

* use lowercase CC/CXX env vars for cc crate cross-compilation ([0556b08](https://github.com/hyperi-io/hyperi-ci/commit/0556b087f5c19bb2a46b66783ec23c599a5ada0f))

## [1.0.42](https://github.com/hyperi-io/hyperi-ci/compare/v1.0.41...v1.0.42) (2026-03-09)


### Bug Fixes

* skip binary packaging for library-only Rust crates ([9ea21e8](https://github.com/hyperi-io/hyperi-ci/commit/9ea21e877c08a0ca34ce5b67b6cb7f8473093061))

## [1.0.41](https://github.com/hyperi-io/hyperi-ci/compare/v1.0.40...v1.0.41) (2026-03-09)


### Bug Fixes

* use --no-cache for uvx during CI stabilisation period ([a6d3a64](https://github.com/hyperi-io/hyperi-ci/commit/a6d3a64d18f616f660756e6e5d41284de13df64a))

## [1.0.40](https://github.com/hyperi-io/hyperi-ci/compare/v1.0.39...v1.0.40) (2026-03-09)


### Bug Fixes

* add confluent-kafka to python native deps config ([3f89b0b](https://github.com/hyperi-io/hyperi-ci/commit/3f89b0b4f1e522cd8dedb59a5e77f9ceaef41de1))

## [1.0.39](https://github.com/hyperi-io/hyperi-ci/compare/v1.0.38...v1.0.39) (2026-03-09)


### Bug Fixes

* use plain string logger calls in native_deps (no kwargs) ([d5ba8a3](https://github.com/hyperi-io/hyperi-ci/commit/d5ba8a31d2fc5543fafd03fa8ec57e986de62586))

## [1.0.38](https://github.com/hyperi-io/hyperi-ci/compare/v1.0.37...v1.0.38) (2026-03-09)


### Bug Fixes

* rename logger kwarg group to dep to avoid reserved name ([9f41643](https://github.com/hyperi-io/hyperi-ci/commit/9f41643958529e5bb564388ad347710395eca5fd))

## [1.0.37](https://github.com/hyperi-io/hyperi-ci/compare/v1.0.36...v1.0.37) (2026-03-09)


### Bug Fixes

* replace hardcoded native dep detection with config-driven system ([e8e8a57](https://github.com/hyperi-io/hyperi-ci/commit/e8e8a5718a69eea383f4e3fd70caa6410823edbc))

## [1.0.36](https://github.com/hyperi-io/hyperi-ci/compare/v1.0.35...v1.0.36) (2026-03-09)


### Bug Fixes

* check libprotobuf-dev package not just protoc binary for well-known types ([fad0328](https://github.com/hyperi-io/hyperi-ci/commit/fad0328e407f0e5d6e4248810ed989a5a0184f53))

## [1.0.35](https://github.com/hyperi-io/hyperi-ci/compare/v1.0.34...v1.0.35) (2026-03-09)


### Bug Fixes

* install protoc independently of rdkafka check on ARC runners ([7c2ac4c](https://github.com/hyperi-io/hyperi-ci/commit/7c2ac4c88f74ef5b37be513a649951cf553ace8f))

## [1.0.34](https://github.com/hyperi-io/hyperi-ci/compare/v1.0.33...v1.0.34) (2026-03-09)


### Bug Fixes

* add libprotobuf-dev to install system deps for protoc well-known types ([5eeaa81](https://github.com/hyperi-io/hyperi-ci/commit/5eeaa817e8a931097bb8561fd89ca2186ab8955b))

## [1.0.33](https://github.com/hyperi-io/hyperi-ci/compare/v1.0.32...v1.0.33) (2026-03-09)


### Bug Fixes

* detect protoc/rdkafka deps from Cargo.toml when Cargo.lock absent ([91db4d3](https://github.com/hyperi-io/hyperi-ci/commit/91db4d3800420bb3cd47ee3cf5c5a0c5ceaeb543))

## [1.0.32](https://github.com/hyperi-io/hyperi-ci/compare/v1.0.31...v1.0.32) (2026-03-09)


### Bug Fixes

* add JFROG_USERNAME secret for JFrog publish auth ([6959121](https://github.com/hyperi-io/hyperi-ci/commit/6959121544611bc78ff59faaf7a132952bd55c4d))

## [1.0.31](https://github.com/hyperi-io/hyperi-ci/compare/v1.0.30...v1.0.31) (2026-03-09)


### Bug Fixes

* use _token username for JFrog PyPI publish ([3190913](https://github.com/hyperi-io/hyperi-ci/commit/3190913ecf3c8251c483f0f52dfb7d74956c91bf))

## [1.0.30](https://github.com/hyperi-io/hyperi-ci/compare/v1.0.29...v1.0.30) (2026-03-09)


### Bug Fixes

* use hyperi-ci build in publish step for sdist exclusions ([51698e0](https://github.com/hyperi-io/hyperi-ci/commit/51698e0b27c18d8d8e861099463a89e965dff714))

## [1.0.29](https://github.com/hyperi-io/hyperi-ci/compare/v1.0.28...v1.0.29) (2026-03-09)


### Bug Fixes

* auto-exclude AI agent dirs and org submodules from sdist ([6f7210f](https://github.com/hyperi-io/hyperi-ci/commit/6f7210f422f3ccdec0e0a1396bf3dc944194dce2))

## [1.0.28](https://github.com/hyperi-io/hyperi-ci/compare/v1.0.27...v1.0.28) (2026-03-09)


### Bug Fixes

* remove UV_EXTRA_INDEX_URL from publish install deps step ([74cd699](https://github.com/hyperi-io/hyperi-ci/commit/74cd699a4a38837eaee46826c80439b1980d4098))

## [1.0.27](https://github.com/hyperi-io/hyperi-ci/compare/v1.0.26...v1.0.27) (2026-03-09)


### Bug Fixes

* remove UV_EXTRA_INDEX_URL from dep resolution steps ([5e68a45](https://github.com/hyperi-io/hyperi-ci/commit/5e68a4555a33874de887480c07e94a672e6876a3))

## [1.0.26](https://github.com/hyperi-io/hyperi-ci/compare/v1.0.25...v1.0.26) (2026-03-09)


### Bug Fixes

* use unauthenticated JFrog URL for dep resolution ([1f642b3](https://github.com/hyperi-io/hyperi-ci/commit/1f642b32b719a9e65c00d99659d03145364185f1))

## [1.0.25](https://github.com/hyperi-io/hyperi-ci/compare/v1.0.24...v1.0.25) (2026-03-09)


### Bug Fixes

* restore JFrog index per-step with token guard ([6a4a522](https://github.com/hyperi-io/hyperi-ci/commit/6a4a522da8216a7973ab2160f7f1e3610718b110))

## [1.0.24](https://github.com/hyperi-io/hyperi-ci/compare/v1.0.23...v1.0.24) (2026-03-09)


### Bug Fixes

* use uvx for standalone quality tools and checkout submodules ([9948535](https://github.com/hyperi-io/hyperi-ci/commit/994853566ee7755b3e77658e97e324851bb42039))

## [1.0.23](https://github.com/hyperi-io/hyperi-ci/compare/v1.0.22...v1.0.23) (2026-03-09)


### Bug Fixes

* pass pyproject.toml config to bandit ([d71f134](https://github.com/hyperi-io/hyperi-ci/commit/d71f1341f3428fa54440cb4d0248f98028ab931d))

## [1.0.22](https://github.com/hyperi-io/hyperi-ci/compare/v1.0.21...v1.0.22) (2026-03-09)


### Bug Fixes

* remove UV_EXTRA_INDEX_URL from python-ci workflow ([b15f9f4](https://github.com/hyperi-io/hyperi-ci/commit/b15f9f43520f6830d2ebfe24315d178de03ebd44))

## [1.0.21](https://github.com/hyperi-io/hyperi-ci/compare/v1.0.20...v1.0.21) (2026-03-09)


### Bug Fixes

* always install semantic-release plugins ([c2e2e8c](https://github.com/hyperi-io/hyperi-ci/commit/c2e2e8c0f2a4f2f2ca1c03c53eff9dca434e2c49))

## [1.0.20](https://github.com/hyperi-io/hyperi-ci/compare/v1.0.19...v1.0.20) (2026-03-09)


### Bug Fixes

* package config in wheel, publish to PyPI ([1b536a4](https://github.com/hyperi-io/hyperi-ci/commit/1b536a47ae7a9e59c07cfcabc3830744f932b5b2))
* simplify PyPI publish to use token ([f5ff6f9](https://github.com/hyperi-io/hyperi-ci/commit/f5ff6f96f67bfc509456e558a3d13098c906931f))

## [1.0.19](https://github.com/hyperi-io/hyperi-ci/compare/v1.0.18...v1.0.19) (2026-03-09)


### Bug Fixes

* add semgrep SAST to all language quality pipelines ([a7e9532](https://github.com/hyperi-io/hyperi-ci/commit/a7e95328a10b7ab1e246d51a1399ae71b958b7e4))
* run semgrep via uvx, add --refresh to all workflows ([9f13069](https://github.com/hyperi-io/hyperi-ci/commit/9f13069982138771af83e8421445fb5f3bb4cf2f))

## [1.0.18](https://github.com/hyperi-io/hyperi-ci/compare/v1.0.17...v1.0.18) (2026-03-09)


### Bug Fixes

* add semgrep SAST to Python quality pipeline ([3522a01](https://github.com/hyperi-io/hyperi-ci/commit/3522a01205f32551fe890dae15d22490ea440721))

## [1.0.17](https://github.com/hyperi-io/hyperi-ci/compare/v1.0.16...v1.0.17) (2026-03-09)


### Bug Fixes

* replace pyright with ty for Python type checking ([100fa5d](https://github.com/hyperi-io/hyperi-ci/commit/100fa5d7d2f2a424c7e4e707182f85a3fffcd7d6))

## [1.0.16](https://github.com/hyperi-io/hyperi-ci/compare/v1.0.15...v1.0.16) (2026-03-09)


### Bug Fixes

* add NODE_OPTIONS for pyright OOM in quality job ([250e7c3](https://github.com/hyperi-io/hyperi-ci/commit/250e7c368af6e18a25715bdf261a965afa1326cd))

## [1.0.15](https://github.com/hyperi-io/hyperi-ci/compare/v1.0.14...v1.0.15) (2026-03-09)


### Bug Fixes

* resolve project tools via uv run when not on PATH ([1262da4](https://github.com/hyperi-io/hyperi-ci/commit/1262da441ade635f5adb45899d0286a574f948c0))

## [1.0.14](https://github.com/hyperi-io/hyperi-ci/compare/v1.0.13...v1.0.14) (2026-03-09)


### Bug Fixes

* install all extras in python CI workflow ([2ce0422](https://github.com/hyperi-io/hyperi-ci/commit/2ce0422b709aa9198c87b3f84e7612013b6a6d47))

## [1.0.13](https://github.com/hyperi-io/hyperi-ci/compare/v1.0.12...v1.0.13) (2026-03-09)


### Bug Fixes

* skip JFrog index for OSS projects and add publish-target to workflow ([82e046c](https://github.com/hyperi-io/hyperi-ci/commit/82e046c38f15ec57e487c9d3a56ef2e4d9edeb46))

## [1.0.12](https://github.com/hyperi-io/hyperi-ci/compare/v1.0.11...v1.0.12) (2026-03-09)


### Bug Fixes

* migrate tool auto-fixes releaserc, license, and broken symlinks ([63153a0](https://github.com/hyperi-io/hyperi-ci/commit/63153a0b239346d9fe6fba9dcd3bb1a5472eb514))

## [1.0.11](https://github.com/hyperi-io/hyperi-ci/compare/v1.0.10...v1.0.11) (2026-03-08)


### Bug Fixes

* add @semantic-release/exec to releaserc template ([dcdbae2](https://github.com/hyperi-io/hyperi-ci/commit/dcdbae2616b03483522859a61c519bcb7fd1d71e))

## [1.0.10](https://github.com/hyperi-io/hyperi-ci/compare/v1.0.9...v1.0.10) (2026-03-08)


### Bug Fixes

* complete Go handlers and cross-language publish infra ([038167e](https://github.com/hyperi-io/hyperi-ci/commit/038167e3793ef2e1f08f872094adba526ff6b19e))

## [1.0.9](https://github.com/hyperi-io/hyperi-ci/compare/v1.0.8...v1.0.9) (2026-03-08)


### Bug Fixes

* add post-build verification, binary packaging, and test threading ([a165b4f](https://github.com/hyperi-io/hyperi-ci/commit/a165b4fcafa1e31cd4d55cd2f33fe468d0e7ad20))

## [1.0.8](https://github.com/hyperi-io/hyperi-ci/compare/v1.0.7...v1.0.8) (2026-03-07)


### Bug Fixes

* use .tmp/ for cross-sysroot instead of /tmp ([8d05365](https://github.com/hyperi-io/hyperi-ci/commit/8d053650e2b40c55986cab806e4188237840de67))

## [1.0.7](https://github.com/hyperi-io/hyperi-ci/compare/v1.0.6...v1.0.7) (2026-03-07)


### Bug Fixes

* create g++ wrapper for cross-compilation sysroot ([ce1b8ab](https://github.com/hyperi-io/hyperi-ci/commit/ce1b8ab80fd9a42e63cad61f9198caf7f26061d5))

## [1.0.6](https://github.com/hyperi-io/hyperi-ci/compare/v1.0.5...v1.0.6) (2026-03-07)


### Bug Fixes

* always update apt cache when cross sysroot needs packages ([c13cdfa](https://github.com/hyperi-io/hyperi-ci/commit/c13cdfa321ec7f43193ac68f094d976b32adbb65))

## [1.0.5](https://github.com/hyperi-io/hyperi-ci/compare/v1.0.4...v1.0.5) (2026-03-07)


### Bug Fixes

* add sysroot include paths for cmake cross-compilation ([e9e8413](https://github.com/hyperi-io/hyperi-ci/commit/e9e841314df7d6f5a2477cb7420fc40b35c1ea96))

## [1.0.4](https://github.com/hyperi-io/hyperi-ci/compare/v1.0.3...v1.0.4) (2026-03-07)


### Bug Fixes

* skip pre-installed tools on ARC runners ([a702704](https://github.com/hyperi-io/hyperi-ci/commit/a7027049928c5b14dc4829b80bd99bc9ebb0c2bc))
* wire workflows to use ARC pre-installed tools ([fb61a9f](https://github.com/hyperi-io/hyperi-ci/commit/fb61a9f018aa5a8534bbac74914c67527a50542e))

## [1.0.3](https://github.com/hyperi-io/hyperi-ci/compare/v1.0.2...v1.0.3) (2026-03-06)


### Bug Fixes

* port cross-compilation sysroot from old CI ([770a1d2](https://github.com/hyperi-io/hyperi-ci/commit/770a1d27f5b1251ee777be715afde5d1a78b49af))

## [1.0.2](https://github.com/hyperi-io/hyperi-ci/compare/v1.0.1...v1.0.2) (2026-03-06)


### Bug Fixes

* clear host linker flags for cross-compilation builds ([295e3af](https://github.com/hyperi-io/hyperi-ci/commit/295e3af9b031376d1b3af2b82cc270756f8a2b94))

## [1.0.1](https://github.com/hyperi-io/hyperi-ci/compare/v1.0.0...v1.0.1) (2026-03-06)


### Bug Fixes

* install rust cross-compilation targets before build ([2e083c4](https://github.com/hyperi-io/hyperi-ci/commit/2e083c47d896ab837a1a49a829a4196409b62dc7))

# 1.0.0 (2026-03-06)


### Bug Fixes

* add C/C++ deps to rust test project and cross-compile support ([025bb96](https://github.com/hyperi-io/hyperi-ci/commit/025bb96113baa9d870daeeacb173d8892e2f0a63))
* add CI tooling, publish pipelines, and self-hosting CI ([14693f1](https://github.com/hyperi-io/hyperi-ci/commit/14693f11558eacb8c4c8a522fe65f9b5ebf44332))
* add git credentials for private repo access in CI workflows ([48f2329](https://github.com/hyperi-io/hyperi-ci/commit/48f2329ae0f488b7d51bc10b0978670d4b117136))
* add hyperi-ai standards submodule ([9fe1685](https://github.com/hyperi-io/hyperi-ci/commit/9fe1685419076f5234c93e5f8289e1c27f77d5d9))
* make init existing-project-smart ([2aafae3](https://github.com/hyperi-io/hyperi-ci/commit/2aafae36d956dd1368d91fbc386bf226e8022cdc))
* pin hyperi-pylib to exact version 2.24.1 ([efbcff7](https://github.com/hyperi-io/hyperi-ci/commit/efbcff766ea8f4f051b9df8bf521168468c763cb))
* releaserc indent, optional cargo deny, uv cache ([74b63af](https://github.com/hyperi-io/hyperi-ci/commit/74b63af8edb92b9d7c30e65d8511de9ceccab92d))
* remove git credentials step (hyperi-ci is now public) ([1b24c63](https://github.com/hyperi-io/hyperi-ci/commit/1b24c63c3c78699adf01ea04002031ec7ac9d647))
* remove GITHUB_TOKEN from workflow_call secrets (reserved name) ([2c3f330](https://github.com/hyperi-io/hyperi-ci/commit/2c3f330ee648b09fc8f2380d45f4856d128bc609))
* remove JFrog index from HYPERCI_INSTALL ([f37a2c0](https://github.com/hyperi-io/hyperi-ci/commit/f37a2c0868718432a2fc3a935850aee3cfd6175f))
* ts quality handler tries common tsc script names ([fd9c628](https://github.com/hyperi-io/hyperi-ci/commit/fd9c628576874d3a5512fa625fd72efdb514f712))
* use archive URL to avoid submodule clone during install ([439b8ea](https://github.com/hyperi-io/hyperi-ci/commit/439b8ea759bae3687578075dd9d0fad0240c4614))
* use cross-repo token for private git access and update actions to latest ([b35f80d](https://github.com/hyperi-io/hyperi-ci/commit/b35f80d634bc3bf75128a2f03983ae0f81b316f8))
* use GIT_TOKEN secret (org-wide) for private repo access ([2f3a813](https://github.com/hyperi-io/hyperi-ci/commit/2f3a8133dcb194d73e20bca10105d548562de44f))
* workflow template triggers on all branches and adds workflow_dispatch ([d749632](https://github.com/hyperi-io/hyperi-ci/commit/d7496321e853b7712ae9f07052d9805b77931e47))


### Features

* add init command for project scaffolding ([80fb1f5](https://github.com/hyperi-io/hyperi-ci/commit/80fb1f5509075d59b502295a17343cc7abd20f36))
* add migrate command and per-language runner defaults ([8c370a6](https://github.com/hyperi-io/hyperi-ci/commit/8c370a66c468ab4428522afd98e1bf0465787228))
* add publish handlers for all languages ([6b06477](https://github.com/hyperi-io/hyperi-ci/commit/6b06477db73d58d81c86b6072e0a651507c7b798))
* add reusable CI workflow templates ([0262164](https://github.com/hyperi-io/hyperi-ci/commit/026216415768d904a48123506b383f1fc43f337c))
* add trigger, watch, and logs commands ([72ccd89](https://github.com/hyperi-io/hyperi-ci/commit/72ccd89240fe7a788a22e3afbbb361b3e63e1c56))
* initial hyperi-ci package ([8aeabbe](https://github.com/hyperi-io/hyperi-ci/commit/8aeabbe703b60f651f48c1b5413e1bcced212ead))
