# Changelog

## [1.0.0-rc.5](https://github.com/sj-tech-sweden/stockwire-rental/compare/1.0.0-rc.4...1.0.0-rc.5) (2027-01-01)


### Features

* **deps:** update dependency pydantic-settings to v2.17.0 ([#1242](https://github.com/sj-tech-sweden/stockwire-rental/issues/1242)) ([6499b82](https://github.com/sj-tech-sweden/stockwire-rental/commit/6499b82721c4cacc33fa03b39f9ba27ed9bd49e1))

## [1.0.0-rc.4](https://github.com/sj-tech-sweden/stockwire-rental/compare/1.0.0-rc.3...1.0.0-rc.4) (2027-01-01)


### Features

* **jobs:** open packing from a job and save a default jobs view ([#1240](https://github.com/sj-tech-sweden/stockwire-rental/issues/1240)) ([3c6e252](https://github.com/sj-tech-sweden/stockwire-rental/commit/3c6e252f0b00c62c712789d6423381f4c6f86f4a))

## [1.0.0-rc.3](https://github.com/sj-tech-sweden/stockwire-rental/compare/1.0.0-rc.2...1.0.0-rc.3) (2027-01-01)


### Features

* **inventory:** move, place and find quantity items on the 3d map ([#1239](https://github.com/sj-tech-sweden/stockwire-rental/issues/1239)) ([5b78ec0](https://github.com/sj-tech-sweden/stockwire-rental/commit/5b78ec0c2fe75d771d09b73b70d809918b538444))
* **inventory:** show items counted by quantity on the 3D map ([#1234](https://github.com/sj-tech-sweden/stockwire-rental/issues/1234)) ([105d5df](https://github.com/sj-tech-sweden/stockwire-rental/commit/105d5df30d6e84d328b24a6677910a989d4a85ad))


### Bug Fixes

* **inventory:** show what the maps and pick list left out ([#1237](https://github.com/sj-tech-sweden/stockwire-rental/issues/1237)) ([d9bcedc](https://github.com/sj-tech-sweden/stockwire-rental/commit/d9bcedc04fd811b39d098e41986e83232e9111b7))

## [1.0.0-rc.2](https://github.com/sj-tech-sweden/stockwire-rental/compare/1.0.0-rc.1...1.0.0-rc.2) (2026-12-31)


### Bug Fixes

* **assistant:** don't show internal errors in the chat and mcp server ([#1230](https://github.com/sj-tech-sweden/stockwire-rental/issues/1230)) ([cf5cb0b](https://github.com/sj-tech-sweden/stockwire-rental/commit/cf5cb0b6ceacdb14d9e1f7127b05974974d964f1))
* **offline:** save the app's files for offline use again ([#1233](https://github.com/sj-tech-sweden/stockwire-rental/issues/1233)) ([063190e](https://github.com/sj-tech-sweden/stockwire-rental/commit/063190e41d9be06ebb0391817ae15666ee68efea))


### Documentation

* **assistant:** explain what mcp needs in kubernetes ([#1231](https://github.com/sj-tech-sweden/stockwire-rental/issues/1231)) ([e1f2159](https://github.com/sj-tech-sweden/stockwire-rental/commit/e1f21594c0a4d4aa1e67668f536254e04f3c1207))

## [1.0.0-rc.1](https://github.com/sj-tech-sweden/stockwire-rental/compare/0.52.0...1.0.0-rc.1) (2026-12-31)


### Features

* **deps:** update backend dependencies ([#1218](https://github.com/sj-tech-sweden/stockwire-rental/issues/1218)) ([9a9e111](https://github.com/sj-tech-sweden/stockwire-rental/commit/9a9e111aa4f2f5d853ee11edeedc13b463aa6aae))
* **inventory:** add floors, stairs and elevators to the maps ([#1225](https://github.com/sj-tech-sweden/stockwire-rental/issues/1225)) ([a63fc1a](https://github.com/sj-tech-sweden/stockwire-rental/commit/a63fc1a28535b730eba46d9c01816d77225f969b))
* **inventory:** give each warehouse address its own map ([#1223](https://github.com/sj-tech-sweden/stockwire-rental/issues/1223)) ([00d0f4b](https://github.com/sj-tech-sweden/stockwire-rental/commit/00d0f4b793a280f1c277e285a1b0eca3bee4f4ce))
* **inventory:** select every device or product that matches a search ([#1220](https://github.com/sj-tech-sweden/stockwire-rental/issues/1220)) ([6d9450f](https://github.com/sj-tech-sweden/stockwire-rental/commit/6d9450ffb85eefa7458a71301e6c7cc354fe59e9))


### Bug Fixes

* **deps:** update dependency @sj-tech-sweden/ui to v0.12.1 ([#1219](https://github.com/sj-tech-sweden/stockwire-rental/issues/1219)) ([5996a20](https://github.com/sj-tech-sweden/stockwire-rental/commit/5996a20432b7bd08bb9ef77f16c9756522e45b2d))
* **deps:** update dependency fastapi to v0.170.7 ([#1213](https://github.com/sj-tech-sweden/stockwire-rental/issues/1213)) ([ba77191](https://github.com/sj-tech-sweden/stockwire-rental/commit/ba77191ff4d3f46df52071f0c888af76616c9807))
* **deps:** update dependency fastapi to v0.170.9 ([#1224](https://github.com/sj-tech-sweden/stockwire-rental/issues/1224)) ([790f51d](https://github.com/sj-tech-sweden/stockwire-rental/commit/790f51dd4f51dc8956e31b3f059af64118fdef57))
* **deps:** use a safe minimatch version in the PWA folder ([#1214](https://github.com/sj-tech-sweden/stockwire-rental/issues/1214)) ([3065aef](https://github.com/sj-tech-sweden/stockwire-rental/commit/3065aef03201b0b2f3b7ee4fa067b9d8fb53feb4))
* **inventory:** keep heights and floor images right when locations change ([#1229](https://github.com/sj-tech-sweden/stockwire-rental/issues/1229)) ([93030e3](https://github.com/sj-tech-sweden/stockwire-rental/commit/93030e3c803016a9ba884608b8f5317209aa2ade))
* **inventory:** keep reference images and floors on the right map ([#1226](https://github.com/sj-tech-sweden/stockwire-rental/issues/1226)) ([65f2fb0](https://github.com/sj-tech-sweden/stockwire-rental/commit/65f2fb0ea7ae30d8cdda0a1ab0155f72981bda2d))
* **inventory:** place partial floors right and keep the image of a floor ([#1227](https://github.com/sj-tech-sweden/stockwire-rental/issues/1227)) ([c9312a0](https://github.com/sj-tech-sweden/stockwire-rental/commit/c9312a056973ad84931156dd485de0836c747269))
* **inventory:** show the full path of locations ([#1221](https://github.com/sj-tech-sweden/stockwire-rental/issues/1221)) ([c2de4fa](https://github.com/sj-tech-sweden/stockwire-rental/commit/c2de4fa951d9c9bc70f43d67ab11eb88ae0d2ac2))
* **settings:** don't offer an older version as an update ([aa879ab](https://github.com/sj-tech-sweden/stockwire-rental/commit/aa879ab6b4e8caa1beca8709bb613fced4aea0d7))


### Miscellaneous

* **release:** prepare the 1.0.0 release candidate ([aa879ab](https://github.com/sj-tech-sweden/stockwire-rental/commit/aa879ab6b4e8caa1beca8709bb613fced4aea0d7))

## [0.52.0](https://github.com/sj-tech-sweden/stockwire-rental/compare/0.51.0...0.52.0) (2026-12-30)


### Features

* **deps:** update backend dependencies ([#1210](https://github.com/sj-tech-sweden/stockwire-rental/issues/1210)) ([9c78927](https://github.com/sj-tech-sweden/stockwire-rental/commit/9c789274a13b734abd622e055e8e9cd3817a2783))
* **inventory:** support several owners for one bulk product ([#1212](https://github.com/sj-tech-sweden/stockwire-rental/issues/1212)) ([6352cbf](https://github.com/sj-tech-sweden/stockwire-rental/commit/6352cbf1f573b400d6197dc8c4ac585e653ee63b))


### Bug Fixes

* **deps:** update backend dependencies ([#1208](https://github.com/sj-tech-sweden/stockwire-rental/issues/1208)) ([0158562](https://github.com/sj-tech-sweden/stockwire-rental/commit/015856273f5237e769df16f32775d837be2ee6c7))
* **deps:** update frontend dependencies ([#1207](https://github.com/sj-tech-sweden/stockwire-rental/issues/1207)) ([a191e4e](https://github.com/sj-tech-sweden/stockwire-rental/commit/a191e4e14528d75b8e13ed5aacec8b90f6cd5742))

## [0.51.0](https://github.com/sj-tech-sweden/stockwire-rental/compare/0.50.0...0.51.0) (2026-12-29)


### Features

* **assistant:** add claude as a model ([#1200](https://github.com/sj-tech-sweden/stockwire-rental/issues/1200)) ([3d9b8bf](https://github.com/sj-tech-sweden/stockwire-rental/commit/3d9b8bf179a35ca26fc5beeb55b67058f52d664b))
* **assistant:** ask before changes, and add roles, lookups and new jobs ([#1201](https://github.com/sj-tech-sweden/stockwire-rental/issues/1201)) ([7e7b320](https://github.com/sj-tech-sweden/stockwire-rental/commit/7e7b3209a0e836c8db29ba66642dd2f7acda74f1))
* **deps:** update backend dependencies ([#1205](https://github.com/sj-tech-sweden/stockwire-rental/issues/1205)) ([45c8085](https://github.com/sj-tech-sweden/stockwire-rental/commit/45c80856ee2768f90e71d96f691f8c9073e70ecc))
* **deps:** update dependency @sj-tech-sweden/3d-models to ^0.5.0 ([#1195](https://github.com/sj-tech-sweden/stockwire-rental/issues/1195)) ([65b29a6](https://github.com/sj-tech-sweden/stockwire-rental/commit/65b29a65061c55fd1b42882d37227affd52f6374))
* **deps:** update dependency fastapi to v0.169.1 ([#1199](https://github.com/sj-tech-sweden/stockwire-rental/issues/1199)) ([371a4f5](https://github.com/sj-tech-sweden/stockwire-rental/commit/371a4f5f32fa90f453ac51ff22131cef4cefe372))
* **deps:** update frontend dependencies ([#1196](https://github.com/sj-tech-sweden/stockwire-rental/issues/1196)) ([727b098](https://github.com/sj-tech-sweden/stockwire-rental/commit/727b0989575f4483c16def1c87567836bb0e6442))
* **help:** show every user how to connect the claude app ([#1202](https://github.com/sj-tech-sweden/stockwire-rental/issues/1202)) ([8463f75](https://github.com/sj-tech-sweden/stockwire-rental/commit/8463f75c809079882ab674bb006c89caa0067483))
* **inventory:** add 18 3D models and an instruments group ([#1193](https://github.com/sj-tech-sweden/stockwire-rental/issues/1193)) ([ffa5150](https://github.com/sj-tech-sweden/stockwire-rental/commit/ffa51504800e7c7ce40017b6536b43645d75420f))
* **inventory:** choose the color of a 3D model's cloth or lacquer ([#1197](https://github.com/sj-tech-sweden/stockwire-rental/issues/1197)) ([a4481d4](https://github.com/sj-tech-sweden/stockwire-rental/commit/a4481d4f0743e238aa3fbbb6bba4112f0832ff68))
* **labels:** add the shared label editor and print with the shared package ([#1190](https://github.com/sj-tech-sweden/stockwire-rental/issues/1190)) ([3c167d0](https://github.com/sj-tech-sweden/stockwire-rental/commit/3c167d095efbc1b86446e34a191687fd6cca8520))
* **packing:** pack a job in open cases ([#1203](https://github.com/sj-tech-sweden/stockwire-rental/issues/1203)) ([be6f7c4](https://github.com/sj-tech-sweden/stockwire-rental/commit/be6f7c480fec814e6f172925027d597503e4c932))
* **settings:** turn modules on or off per role and user ([#1191](https://github.com/sj-tech-sweden/stockwire-rental/issues/1191)) ([1f00e8d](https://github.com/sj-tech-sweden/stockwire-rental/commit/1f00e8d15fcf3c39d07d438745c00ef75691d22a))


### Bug Fixes

* **assistant:** make the mcp server work and fix the chat ([#1198](https://github.com/sj-tech-sweden/stockwire-rental/issues/1198)) ([7363080](https://github.com/sj-tech-sweden/stockwire-rental/commit/7363080f912f0102e8cad620806b44c8fa98af63))
* **deps:** update dependency minimatch to v11.0.30 ([#1206](https://github.com/sj-tech-sweden/stockwire-rental/issues/1206)) ([e576f53](https://github.com/sj-tech-sweden/stockwire-rental/commit/e576f53c57101d8d495081a4abcf441e3c2cdb39))
* **deps:** update dependency vue-i18n to v11.7.2 ([#1204](https://github.com/sj-tech-sweden/stockwire-rental/issues/1204)) ([1e74051](https://github.com/sj-tech-sweden/stockwire-rental/commit/1e7405117ab62bd3dd69a5e94951eda6c191e3f1))

## [0.50.0](https://github.com/sj-tech-sweden/stockwire-rental/compare/0.49.0...0.50.0) (2026-12-26)


### Features

* **deps:** update dependency @sj-tech-sweden/ui to ^0.5.0 ([#1165](https://github.com/sj-tech-sweden/stockwire-rental/issues/1165)) ([ef2d4ee](https://github.com/sj-tech-sweden/stockwire-rental/commit/ef2d4ee64b766c3ccd3417cfb7696f8cfae84fb4))
* **inventory:** add 26 built-in 3D models and search for them ([#1169](https://github.com/sj-tech-sweden/stockwire-rental/issues/1169)) ([d269757](https://github.com/sj-tech-sweden/stockwire-rental/commit/d2697570238dedbc001a3e0a655fc3fd08faa5e2))
* **inventory:** add 29 3D models and give the suggested categories one ([#1177](https://github.com/sj-tech-sweden/stockwire-rental/issues/1177)) ([b07ad95](https://github.com/sj-tech-sweden/stockwire-rental/commit/b07ad956397c093d2255878f19264eabb24c2755))
* **inventory:** make categories easier to view and edit ([#1176](https://github.com/sj-tech-sweden/stockwire-rental/issues/1176)) ([3594d91](https://github.com/sj-tech-sweden/stockwire-rental/commit/3594d91de5f4f1b0b22fd1a39cc040e84b8807b8))
* **inventory:** show one warehouse at a time in the 3d map ([#1188](https://github.com/sj-tech-sweden/stockwire-rental/issues/1188)) ([fed3f4a](https://github.com/sj-tech-sweden/stockwire-rental/commit/fed3f4a958a9f78e024f356bf6e758a0a0498cc9))
* **ui:** show the rows of lists as cards on a phone ([#1179](https://github.com/sj-tech-sweden/stockwire-rental/issues/1179)) ([9ff4bdf](https://github.com/sj-tech-sweden/stockwire-rental/commit/9ff4bdfda935bdd2df85e1c576e27b99b2490e15))
* **ui:** use the new font and outlined green buttons ([#1180](https://github.com/sj-tech-sweden/stockwire-rental/issues/1180)) ([d816acf](https://github.com/sj-tech-sweden/stockwire-rental/commit/d816acf108da8a48ce195b74e6bb0cbba0cc6b48))
* **ui:** use the shared base look, side menu, scanner and undo buttons ([#1167](https://github.com/sj-tech-sweden/stockwire-rental/issues/1167)) ([d000cbb](https://github.com/sj-tech-sweden/stockwire-rental/commit/d000cbb424f72f8829e39431b34be55bc0dcf9ac))
* **ui:** use the shared dialogs, questions and number fields ([#1166](https://github.com/sj-tech-sweden/stockwire-rental/issues/1166)) ([1cdcaee](https://github.com/sj-tech-sweden/stockwire-rental/commit/1cdcaeee9e98f737ab7e2ab4f0c6693771655bd5))
* **ui:** use the shared dialogs, questions with a field, and password and copy fields ([#1171](https://github.com/sj-tech-sweden/stockwire-rental/issues/1171)) ([b523ddb](https://github.com/sj-tech-sweden/stockwire-rental/commit/b523ddb5180909b33c2f53400119eef53906e177))
* **ui:** use the shared messages, status labels, search lists and file fields ([#1168](https://github.com/sj-tech-sweden/stockwire-rental/issues/1168)) ([33397fc](https://github.com/sj-tech-sweden/stockwire-rental/commit/33397fc4314f7264844db6bb1dccc7f1b056f9e8))
* **ui:** use the shared table for lists, with columns that can be chosen ([#1174](https://github.com/sj-tech-sweden/stockwire-rental/issues/1174)) ([3ebccdf](https://github.com/sj-tech-sweden/stockwire-rental/commit/3ebccdf7e66a97f6a7f64db9614313ac610915a7))
* **venues:** open linked venues in Stagewire ([#1172](https://github.com/sj-tech-sweden/stockwire-rental/issues/1172)) ([ccdae3c](https://github.com/sj-tech-sweden/stockwire-rental/commit/ccdae3c13ee358a1500ec796af67d2ac14352b74))


### Bug Fixes

* **deps:** update dependency @sj-tech-sweden/ui to v0.11.1 ([#1187](https://github.com/sj-tech-sweden/stockwire-rental/issues/1187)) ([8db4783](https://github.com/sj-tech-sweden/stockwire-rental/commit/8db4783092c9da3f1658ae25cabc59f3c7e83d9a))
* **deps:** update dependency @sj-tech-sweden/ui to v0.6.1 ([#1175](https://github.com/sj-tech-sweden/stockwire-rental/issues/1175)) ([8457f89](https://github.com/sj-tech-sweden/stockwire-rental/commit/8457f890eabbde1cb05790a4f90c493b10e76f8e))
* **deps:** update dependency fastapi to v0.168.5 ([#1183](https://github.com/sj-tech-sweden/stockwire-rental/issues/1183)) ([6332baf](https://github.com/sj-tech-sweden/stockwire-rental/commit/6332baf39ee29607c783f5be789bab9ec5e1c954))
* **deps:** update dependency minimatch to v11.0.23 ([#1173](https://github.com/sj-tech-sweden/stockwire-rental/issues/1173)) ([76f93db](https://github.com/sj-tech-sweden/stockwire-rental/commit/76f93db9f8c6f6d3f5f40b9dcdeb1800e8da6327))
* **deps:** update dependency minimatch to v11.0.27 ([#1182](https://github.com/sj-tech-sweden/stockwire-rental/issues/1182)) ([d484961](https://github.com/sj-tech-sweden/stockwire-rental/commit/d4849615113efd36cb4b40eab2edef91bec94de4))
* **deps:** update dependency vue-router to v5.7.7 ([#1163](https://github.com/sj-tech-sweden/stockwire-rental/issues/1163)) ([9a68480](https://github.com/sj-tech-sweden/stockwire-rental/commit/9a68480b06b111e4a51b84e2e02cedd86ffe8884))
* **inventory:** make sorting locations by dragging work ([#1178](https://github.com/sj-tech-sweden/stockwire-rental/issues/1178)) ([3e61d1c](https://github.com/sj-tech-sweden/stockwire-rental/commit/3e61d1c97d27634705d660d0f7c71758b66661f9))
* **inventory:** show a device on the warehouse map without an error ([#1170](https://github.com/sj-tech-sweden/stockwire-rental/issues/1170)) ([6af4dd2](https://github.com/sj-tech-sweden/stockwire-rental/commit/6af4dd2cc7cebc0d1b8b70c195599d9f8806d4dd))
* **ui:** make lists, header and report designer work on a phone ([#1181](https://github.com/sj-tech-sweden/stockwire-rental/issues/1181)) ([75d214e](https://github.com/sj-tech-sweden/stockwire-rental/commit/75d214edb7918ebc4b828e23a99438f0970cd26f))


### Documentation

* update screenshots to the shared look ([#1186](https://github.com/sj-tech-sweden/stockwire-rental/issues/1186)) ([698f4ca](https://github.com/sj-tech-sweden/stockwire-rental/commit/698f4caf799031bfedb536695d94417266a1e33b))

## [0.49.0](https://github.com/sj-tech-sweden/stockwire-rental/compare/0.48.0...0.49.0) (2026-12-24)


### Features

* **deps:** update frontend dependencies ([#1154](https://github.com/sj-tech-sweden/stockwire-rental/issues/1154)) ([67756bd](https://github.com/sj-tech-sweden/stockwire-rental/commit/67756bdd2690b4a8108de52cefb7862797ee435d))
* **finance:** save amounts in the default currency and convert the totals ([#1150](https://github.com/sj-tech-sweden/stockwire-rental/issues/1150)) ([25ea1ca](https://github.com/sj-tech-sweden/stockwire-rental/commit/25ea1caa2f2d798b5b2412bc218ebd3ae73dc69f))
* **inventory:** bulk edit more product fields and list 3D models per category ([#1161](https://github.com/sj-tech-sweden/stockwire-rental/issues/1161)) ([b962c82](https://github.com/sj-tech-sweden/stockwire-rental/commit/b962c82ff5f304a553dd235d858373314f316519))
* **ui:** use the shared date and color fields ([#1159](https://github.com/sj-tech-sweden/stockwire-rental/issues/1159)) ([fbd3721](https://github.com/sj-tech-sweden/stockwire-rental/commit/fbd3721417528e8413d2765a65525d8c75e05562))
* **ui:** use the shared design system ([#1151](https://github.com/sj-tech-sweden/stockwire-rental/issues/1151)) ([7c63924](https://github.com/sj-tech-sweden/stockwire-rental/commit/7c63924efd53ec973534d8b20d5e0904b3c801c4))
* **ui:** use the shared header, login card and page header ([#1157](https://github.com/sj-tech-sweden/stockwire-rental/issues/1157)) ([ec9b762](https://github.com/sj-tech-sweden/stockwire-rental/commit/ec9b762aeeb9e7bb5b1e1855d948d0fbce6267b3))
* **ui:** use the shared light mode ([#1155](https://github.com/sj-tech-sweden/stockwire-rental/issues/1155)) ([494fefe](https://github.com/sj-tech-sweden/stockwire-rental/commit/494fefee0988cd4b711ba69151bcad16d8cdb460))


### Bug Fixes

* **deps:** update dependency @sj-tech-sweden/ui to v0.4.1 ([#1162](https://github.com/sj-tech-sweden/stockwire-rental/issues/1162)) ([49cba14](https://github.com/sj-tech-sweden/stockwire-rental/commit/49cba14eaca239806630d70358be8b0cf06a0ed7))
* **deps:** update dependency boto3 to v1.45.8 ([#1152](https://github.com/sj-tech-sweden/stockwire-rental/issues/1152)) ([cc32897](https://github.com/sj-tech-sweden/stockwire-rental/commit/cc32897b9b879961055aef7e86316bf19bdc2dc9))
* **deps:** update dependency psycopg to v3.3.11 ([#1149](https://github.com/sj-tech-sweden/stockwire-rental/issues/1149)) ([6a5e122](https://github.com/sj-tech-sweden/stockwire-rental/commit/6a5e12203a131b2aca83e2a3388ed2468ae347a1))
* **i18n:** show dates in the language of the app ([#1158](https://github.com/sj-tech-sweden/stockwire-rental/issues/1158)) ([5f3a3ad](https://github.com/sj-tech-sweden/stockwire-rental/commit/5f3a3adf70604eba8aa4c4118f3b3c7575a4d275))
* **offline:** keep the API address when the app starts offline ([#1156](https://github.com/sj-tech-sweden/stockwire-rental/issues/1156)) ([0463286](https://github.com/sj-tech-sweden/stockwire-rental/commit/0463286151b5ed2a9d98f45f6e7207e718b22d39))
* **offline:** never save an offline change twice ([#1153](https://github.com/sj-tech-sweden/stockwire-rental/issues/1153)) ([08ccd31](https://github.com/sj-tech-sweden/stockwire-rental/commit/08ccd316abdc780795866a5db6378a57a487216b))
* problems found in the full review of 0.48.0 ([#1148](https://github.com/sj-tech-sweden/stockwire-rental/issues/1148)) ([962a9c1](https://github.com/sj-tech-sweden/stockwire-rental/commit/962a9c135d932d0aaa15fc9fde8f36ac1fca3642))


### Documentation

* add screenshots for the 0.48.0 highlights ([#1146](https://github.com/sj-tech-sweden/stockwire-rental/issues/1146)) ([0a7c017](https://github.com/sj-tech-sweden/stockwire-rental/commit/0a7c01709e461ba709729b1fe4fcf9bae0d4a3da))

## [0.48.0](https://github.com/sj-tech-sweden/stockwire-rental/compare/0.47.0...0.48.0) (2026-12-23)


### Features

* **auth:** add a warehouse role and hide finances from viewers ([#1121](https://github.com/sj-tech-sweden/stockwire-rental/issues/1121)) ([20ac7a0](https://github.com/sj-tech-sweden/stockwire-rental/commit/20ac7a0af2f41b4f4fd51bfbb4531d21e5b52b79))
* **deps:** update dependency axios to v1.23.0 ([#1127](https://github.com/sj-tech-sweden/stockwire-rental/issues/1127)) ([18cc00b](https://github.com/sj-tech-sweden/stockwire-rental/commit/18cc00b52635c22d606481214a59f0b9ed23a958))
* **deps:** update dependency openai to &gt;=3.75.0,&lt;3.76.0 ([#1130](https://github.com/sj-tech-sweden/stockwire-rental/issues/1130)) ([48782b3](https://github.com/sj-tech-sweden/stockwire-rental/commit/48782b3373ec8daebcad58ebaa880e8ecf683682))
* **deps:** update dependency openai to &gt;=3.76.1,&lt;3.77.0 ([#1138](https://github.com/sj-tech-sweden/stockwire-rental/issues/1138)) ([dfa651f](https://github.com/sj-tech-sweden/stockwire-rental/commit/dfa651f4ea68cce32973db11ca7a42a7a6626560))
* **deps:** update dependency reportlab to &gt;=5,&lt;5.3 ([#1120](https://github.com/sj-tech-sweden/stockwire-rental/issues/1120)) ([77316a0](https://github.com/sj-tech-sweden/stockwire-rental/commit/77316a0bff40676b9891eb0714b3639acdc83d59))
* **deps:** update dependency ubuntu to v26 ([#1141](https://github.com/sj-tech-sweden/stockwire-rental/issues/1141)) ([fe72655](https://github.com/sj-tech-sweden/stockwire-rental/commit/fe7265526ed35af59a53eaf8ce1c9f35e89d27cb))
* **deps:** update frontend dependencies ([#1118](https://github.com/sj-tech-sweden/stockwire-rental/issues/1118)) ([0c9ed8e](https://github.com/sj-tech-sweden/stockwire-rental/commit/0c9ed8e07a457b82f06c8c053d9b73c1dfc970a3))
* **jobs:** let a job have an owner who gets its notifications ([#1131](https://github.com/sj-tech-sweden/stockwire-rental/issues/1131)) ([524e6b7](https://github.com/sj-tech-sweden/stockwire-rental/commit/524e6b759e3ef93b259ce9e9e8e7aa506a8f3ae0))
* **notifications:** tell staff about jobs, crew, defects and maintenance ([#1129](https://github.com/sj-tech-sweden/stockwire-rental/issues/1129)) ([e9bd52c](https://github.com/sj-tech-sweden/stockwire-rental/commit/e9bd52c95d766ff2d02c1b0b10f89aa332738171))
* publish images for arm and install without building ([#1139](https://github.com/sj-tech-sweden/stockwire-rental/issues/1139)) ([f6e58ed](https://github.com/sj-tech-sweden/stockwire-rental/commit/f6e58ed2d11a25bb62ea1ff8ccfff9f7d9a609f8))
* **settings:** add a first start guide and user invitations ([#1142](https://github.com/sj-tech-sweden/stockwire-rental/issues/1142)) ([21c2b62](https://github.com/sj-tech-sweden/stockwire-rental/commit/21c2b62fd17190262d5a21d430239a2738f9a223))
* **settings:** add built-in backup and restore ([#1144](https://github.com/sj-tech-sweden/stockwire-rental/issues/1144)) ([05616e5](https://github.com/sj-tech-sweden/stockwire-rental/commit/05616e5444f4b34992b73f0b6a2ef924f054f94a))
* **settings:** let admins turn modules on and off ([#1122](https://github.com/sj-tech-sweden/stockwire-rental/issues/1122)) ([317b4f4](https://github.com/sj-tech-sweden/stockwire-rental/commit/317b4f4d4b791f889967b3d7eb1f0dfb0435a9c5))


### Bug Fixes

* close security gaps and page errors found in the second 1.0.0 review ([#1143](https://github.com/sj-tech-sweden/stockwire-rental/issues/1143)) ([8e02245](https://github.com/sj-tech-sweden/stockwire-rental/commit/8e022453b9b3e7b778f0ddab7f582c317256c154))
* **custom-fields:** make company fields work and let managers fill fields in ([#1124](https://github.com/sj-tech-sweden/stockwire-rental/issues/1124)) ([793320c](https://github.com/sj-tech-sweden/stockwire-rental/commit/793320cc2f62f647e7f6afbc5df8ff21f12b3f42))
* **deps:** update dependency boto3 to v1.45.7 ([#1134](https://github.com/sj-tech-sweden/stockwire-rental/issues/1134)) ([6569422](https://github.com/sj-tech-sweden/stockwire-rental/commit/6569422076fd842a51115feeaa054d90b87af5d0))
* **docker:** make a fresh install work from phones and other computers ([#1125](https://github.com/sj-tech-sweden/stockwire-rental/issues/1125)) ([d0d0aee](https://github.com/sj-tech-sweden/stockwire-rental/commit/d0d0aeeff111a202889963d3e29530499259d9f0))
* **notifications:** show browser notifications ([#1128](https://github.com/sj-tech-sweden/stockwire-rental/issues/1128)) ([519d897](https://github.com/sj-tech-sweden/stockwire-rental/commit/519d8975b431c8c2de49fd7067f718d0e752378f))
* refuse wrong input with a clear reason ([#1133](https://github.com/sj-tech-sweden/stockwire-rental/issues/1133)) ([c36e00d](https://github.com/sj-tech-sweden/stockwire-rental/commit/c36e00d337764d5a280687559138a72d6371de65))
* save changes made with an api key, and clean up before 1.0.0 ([#1137](https://github.com/sj-tech-sweden/stockwire-rental/issues/1137)) ([aa47e5a](https://github.com/sj-tech-sweden/stockwire-rental/commit/aa47e5a8d791e61c878840264019d9f0d5b44b0f))
* security and reliability fixes before 1.0.0 ([#1117](https://github.com/sj-tech-sweden/stockwire-rental/issues/1117)) ([5ed9907](https://github.com/sj-tech-sweden/stockwire-rental/commit/5ed99077b4824f53eeb67235ae078ebb5dba0df4))
* show notification settings again and fix menu, phone layout and button names ([#1135](https://github.com/sj-tech-sweden/stockwire-rental/issues/1135)) ([2f6011d](https://github.com/sj-tech-sweden/stockwire-rental/commit/2f6011d6df5a24460a001ab076c683f0547cc1cd))
* **ui:** show every row in long lists ([#1123](https://github.com/sj-tech-sweden/stockwire-rental/issues/1123)) ([ab2cbe6](https://github.com/sj-tech-sweden/stockwire-rental/commit/ab2cbe6fd209787c9cc2e2ad9548a896ee94f75a))


### Performance Improvements

* load lists, shortages and pages faster ([#1132](https://github.com/sj-tech-sweden/stockwire-rental/issues/1132)) ([1cf9074](https://github.com/sj-tech-sweden/stockwire-rental/commit/1cf9074e91171c5c36ab43845f44a42d349ea067))


### Documentation

* write the readme for rental companies and add guides for https, backups and upgrades ([#1136](https://github.com/sj-tech-sweden/stockwire-rental/issues/1136)) ([ee6ef2f](https://github.com/sj-tech-sweden/stockwire-rental/commit/ee6ef2f5c4c328773c5aa777564ac9187264ef28))

## [0.47.0](https://github.com/sj-tech-sweden/stockwire-rental/compare/0.46.0...0.47.0) (2026-12-22)


### ⚠ BREAKING CHANGES

* **jobs:** JobRead returns app links in the new external_links list; external_source/external_reference now only carry the Twenty or subrental link. An update must send both link fields together.

### Features

* **deps:** update backend dependencies ([1863141](https://github.com/sj-tech-sweden/stockwire-rental/commit/18631419f9fd3a3ef32d8005ffe54c36bd953812))
* **deps:** update backend dependencies ([68dcc99](https://github.com/sj-tech-sweden/stockwire-rental/commit/68dcc9982495dc539cc6ca98abb298dae436df6f))
* **deps:** update backend dependencies ([#1046](https://github.com/sj-tech-sweden/stockwire-rental/issues/1046)) ([0c2976e](https://github.com/sj-tech-sweden/stockwire-rental/commit/0c2976e7b5b796145e44eb77d934a0271b5cb735))
* **deps:** update backend dependencies ([#995](https://github.com/sj-tech-sweden/stockwire-rental/issues/995)) ([1ca7cd2](https://github.com/sj-tech-sweden/stockwire-rental/commit/1ca7cd286c236794bb327abcd427756df6ba97bf))
* **deps:** update dependency openai to &gt;=3.70.0,&lt;3.71.0 ([#1001](https://github.com/sj-tech-sweden/stockwire-rental/issues/1001)) ([02f825f](https://github.com/sj-tech-sweden/stockwire-rental/commit/02f825f355ddaba8f4e309b301be1f771517d518))
* **deps:** update dependency openai to &gt;=3.71.0,&lt;3.72.0 ([#1003](https://github.com/sj-tech-sweden/stockwire-rental/issues/1003)) ([e0cb586](https://github.com/sj-tech-sweden/stockwire-rental/commit/e0cb586e7fa60bcba45b42dc37b5dcf10a66a374))
* **deps:** update dependency openai to &gt;=3.74.0,&lt;3.75.0 ([#1083](https://github.com/sj-tech-sweden/stockwire-rental/issues/1083)) ([e4e5fb0](https://github.com/sj-tech-sweden/stockwire-rental/commit/e4e5fb05d97617037e95e0b1eafb5eb628b5f292))
* **deps:** update dependency three to ^0.188.0 ([#1086](https://github.com/sj-tech-sweden/stockwire-rental/issues/1086)) ([bc8bd70](https://github.com/sj-tech-sweden/stockwire-rental/commit/bc8bd7024ca6edc3e39ad39ee10e9e2e8c9d8076))
* **deps:** update dependency uvicorn to v0.58.0 ([#1015](https://github.com/sj-tech-sweden/stockwire-rental/issues/1015)) ([a218a8f](https://github.com/sj-tech-sweden/stockwire-rental/commit/a218a8ffd2babee597902a09d5700fe6972a05fb))
* **deps:** update frontend dependencies ([#1047](https://github.com/sj-tech-sweden/stockwire-rental/issues/1047)) ([d2d8e40](https://github.com/sj-tech-sweden/stockwire-rental/commit/d2d8e40a36c8fc2855585f65b3b973f8435bd888))
* **i18n:** translate scan results and errors via message codes ([53fe6c5](https://github.com/sj-tech-sweden/stockwire-rental/commit/53fe6c59972b96f5584cbb4b3847864bb2180dc9))
* **integrations:** add one sync log screen for every integration ([#1059](https://github.com/sj-tech-sweden/stockwire-rental/issues/1059)) ([2f13c33](https://github.com/sj-tech-sweden/stockwire-rental/commit/2f13c333d209f49e3ecce2e3ab9e53dc340f6bc9))
* **integrations:** back off retries of outbox records that fail to push ([#1050](https://github.com/sj-tech-sweden/stockwire-rental/issues/1050)) ([86c8aca](https://github.com/sj-tech-sweden/stockwire-rental/commit/86c8aca040a3af5cc29abb696564adcacfacea57))
* **integrations:** link a job to its partner's job and log partner catalog syncs ([#1039](https://github.com/sj-tech-sweden/stockwire-rental/issues/1039)) ([c410c32](https://github.com/sj-tech-sweden/stockwire-rental/commit/c410c32b6368eb133f337aefc4024ba15c8bd7a5))
* **integrations:** merge fields Stockwire and Twenty both edit against their last agreed value ([#1052](https://github.com/sj-tech-sweden/stockwire-rental/issues/1052)) ([54d0c42](https://github.com/sj-tech-sweden/stockwire-rental/commit/54d0c42ac8b97fe32ddd8fc8bfff076166183e37))
* **integrations:** queue changes of synced records in an outbox written with the change ([#1037](https://github.com/sj-tech-sweden/stockwire-rental/issues/1037)) ([b0bb902](https://github.com/sj-tech-sweden/stockwire-rental/commit/b0bb902d75517388a258eae7d84351878758ed19))
* **integrations:** sync Eventory instances periodically on the shared scheduler ([#1038](https://github.com/sj-tech-sweden/stockwire-rental/issues/1038)) ([0e7c482](https://github.com/sj-tech-sweden/stockwire-rental/commit/0e7c482fbcd923c0f3fc08a44753408f0a2300f3))
* **integrations:** sync opted-in projects to ProductionPlanner periodically ([#1031](https://github.com/sj-tech-sweden/stockwire-rental/issues/1031)) ([00f2292](https://github.com/sj-tech-sweden/stockwire-rental/commit/00f229261c92d571c92bd21fe68bda50019dd5a5))
* **inventory:** add a 3D map tab with a device list and a data check ([#1076](https://github.com/sj-tech-sweden/stockwire-rental/issues/1076)) ([014ff8f](https://github.com/sj-tech-sweden/stockwire-rental/commit/014ff8ffba4629e87b015471fe6fa5185a50f8a2))
* **inventory:** add a 3D warehouse view with a 2D/3D toggle in the locate dialogs ([#1075](https://github.com/sj-tech-sweden/stockwire-rental/issues/1075)) ([345d9fc](https://github.com/sj-tech-sweden/stockwire-rental/commit/345d9fcb51b10c0f78a73381a8eab2f0e1bd91bd))
* **inventory:** add a first-person walkthrough, textures and shadows to the 3D warehouse view ([#1078](https://github.com/sj-tech-sweden/stockwire-rental/issues/1078)) ([ff9ac20](https://github.com/sj-tech-sweden/stockwire-rental/commit/ff9ac2004ac75fabbbb092ba3be6559189ec37cf))
* **inventory:** add a stock movements ledger and store each device's current job ([#1016](https://github.com/sj-tech-sweden/stockwire-rental/issues/1016)) ([7442918](https://github.com/sj-tech-sweden/stockwire-rental/commit/7442918c4da605f8331a5770a25aeb380e016fc4))
* **inventory:** add doors, windows and openings to room walls in the 3D layout editor ([#1101](https://github.com/sj-tech-sweden/stockwire-rental/issues/1101)) ([0153265](https://github.com/sj-tech-sweden/stockwire-rental/commit/01532652c475e1d877bcf734e02d679a98f2ae80))
* **inventory:** add per-site availability and other-site hints on shortages ([db288be](https://github.com/sj-tech-sweden/stockwire-rental/commit/db288be16f95db7b906694ddea2ea97a50e4234a))
* **inventory:** add per-site availability and other-site hints on shortages ([4666162](https://github.com/sj-tech-sweden/stockwire-rental/commit/4666162ce670a19c7b368e16cb46b2d26c1f9a15))
* **inventory:** add sites that top-level zones belong to ([#1062](https://github.com/sj-tech-sweden/stockwire-rental/issues/1062)) ([795ce88](https://github.com/sj-tech-sweden/stockwire-rental/commit/795ce88604018412b41c72160ebad39491430eba))
* **inventory:** add sites to the app: settings, pickers, in-transit status and shortage hints ([#1066](https://github.com/sj-tech-sweden/stockwire-rental/issues/1066)) ([6ba1c70](https://github.com/sj-tech-sweden/stockwire-rental/commit/6ba1c7002c310f5e87fa987fd25b013b1d783aa0))
* **inventory:** add stocktake and cycle counting ([#1081](https://github.com/sj-tech-sweden/stockwire-rental/issues/1081)) ([df868ea](https://github.com/sj-tech-sweden/stockwire-rental/commit/df868ea8abb789e158c2fa387e4d7424342c4d09)), refs [#1006](https://github.com/sj-tech-sweden/stockwire-rental/issues/1006)
* **inventory:** add the 3D warehouse scene builder and data check ([#1074](https://github.com/sj-tech-sweden/stockwire-rental/issues/1074)) ([e7dff7d](https://github.com/sj-tech-sweden/stockwire-rental/commit/e7dff7d907cc30c30e392047d51b4031085696f3))
* **inventory:** add the transfers screen for moving gear between sites ([#1067](https://github.com/sj-tech-sweden/stockwire-rental/issues/1067)) ([e85cdb7](https://github.com/sj-tech-sweden/stockwire-rental/commit/e85cdb770dd3ecb0c44c274f55b51ab248edf017))
* **inventory:** add transfer orders with an in-transit state between sites ([#1063](https://github.com/sj-tech-sweden/stockwire-rental/issues/1063)) ([d490833](https://github.com/sj-tech-sweden/stockwire-rental/commit/d490833facc2530eafbc43922f9c7e79518a6444))
* **inventory:** close short, call back a sent transfer and finish the multi-site gaps ([#1069](https://github.com/sj-tech-sweden/stockwire-rental/issues/1069)) ([58731c2](https://github.com/sj-tech-sweden/stockwire-rental/commit/58731c2f311572125ef29b5beed74dd62a88f34a))
* **inventory:** count bulk stock and consumables by quantity ([a20942c](https://github.com/sj-tech-sweden/stockwire-rental/commit/a20942c0f11e7f8fc5d0f635ca5c2ffb0a18aab8))
* **inventory:** count bulk stock and consumables by quantity ([2789c48](https://github.com/sj-tech-sweden/stockwire-rental/commit/2789c48f1f91c0823dd378c421e490df5519afbe))
* **inventory:** draw new locations in the 3D layout editor and reuse unchanged meshes ([#1092](https://github.com/sj-tech-sweden/stockwire-rental/issues/1092)) ([ae46553](https://github.com/sj-tech-sweden/stockwire-rental/commit/ae46553a5de13cb5f98cef8e5de7a82e77864445))
* **inventory:** draw products as 3D models in the warehouse view ([#1114](https://github.com/sj-tech-sweden/stockwire-rental/issues/1114)) ([fd5bca5](https://github.com/sj-tech-sweden/stockwire-rental/commit/fd5bca531a095588c37f06a843fdc9798efeb5a9))
* **inventory:** edit the warehouse layout in the 3D map with handles, draft, undo and save ([#1091](https://github.com/sj-tech-sweden/stockwire-rental/issues/1091)) ([7fad98b](https://github.com/sj-tech-sweden/stockwire-rental/commit/7fad98bfcaf877f21d3d689919843aeecb5602e7))
* **inventory:** give device status a fixed list and allowed changes ([#1014](https://github.com/sj-tech-sweden/stockwire-rental/issues/1014)) ([a672f16](https://github.com/sj-tech-sweden/stockwire-rental/commit/a672f167bcea91c27b27e45bcdd9f02da31271f5))
* **inventory:** import rooms from DXF and walk between rooms in the 3D view ([#1102](https://github.com/sj-tech-sweden/stockwire-rental/issues/1102)) ([a1b21f9](https://github.com/sj-tech-sweden/stockwire-rental/commit/a1b21f9c3b9937d904ebac5bed632184d6e1d612))
* **inventory:** list devices by sub-location, move several at once, rotate devices and save position on blur ([#1090](https://github.com/sj-tech-sweden/stockwire-rental/issues/1090)) ([4870e1e](https://github.com/sj-tech-sweden/stockwire-rental/commit/4870e1e21579f96a1d30fb5eaa42a387413f5add))
* **inventory:** pick products and devices for a transfer and start one from a product or device ([#1071](https://github.com/sj-tech-sweden/stockwire-rental/issues/1071)) ([3ac4b24](https://github.com/sj-tech-sweden/stockwire-rental/commit/3ac4b24cdb6b7656bd1e47a3cd38ded29c9c3fca))
* **inventory:** place devices in the 3D layout editor: drag, turn, lift and stack ([#1099](https://github.com/sj-tech-sweden/stockwire-rental/issues/1099)) ([2c8fecc](https://github.com/sj-tech-sweden/stockwire-rental/commit/2c8fecc8d0faf44441db65a89188cd9ce648494f))
* **inventory:** place devices in the middle of their location and set a position for cases and floor items ([#1088](https://github.com/sj-tech-sweden/stockwire-rental/issues/1088)) ([7add2c5](https://github.com/sj-tech-sweden/stockwire-rental/commit/7add2c5f25099fba82123fd88fe84dffa5891a6c))
* **inventory:** polish the 3D editor: camera-relative arrows, drag the reference image, outline walls ([3e374a6](https://github.com/sj-tech-sweden/stockwire-rental/commit/3e374a6c2520b40fb667efc19983c5da8b3ab2a7))
* **inventory:** polish the 3D editor: camera-relative arrows, drag the reference image, outline walls ([b0bfb04](https://github.com/sj-tech-sweden/stockwire-rental/commit/b0bfb04722a155e9c045e771e823d591c662183b))
* **inventory:** put a site's LED warehouse id in its controllers' MQTT topics ([#1068](https://github.com/sj-tech-sweden/stockwire-rental/issues/1068)) ([3e23023](https://github.com/sj-tech-sweden/stockwire-rental/commit/3e2302385be1ff24522ba323a4f75ab069c7d578))
* **inventory:** rebuild stock movement history from the scan log ([#1018](https://github.com/sj-tech-sweden/stockwire-rental/issues/1018)) ([aef7730](https://github.com/sj-tech-sweden/stockwire-rental/commit/aef7730eac4af3d41a23110b2a153e4250cb44c9))
* **inventory:** rooms of any shape, distances while placing and sums in number fields ([67d4314](https://github.com/sj-tech-sweden/stockwire-rental/commit/67d43149f02f373854e9a7b5c16aac794313e183))
* **inventory:** rooms of any shape, distances while placing and sums in number fields ([396e0b3](https://github.com/sj-tech-sweden/stockwire-rental/commit/396e0b3f3194fceef43745cb8ca5dfcd4eb2061a))
* **inventory:** trace over a reference image in the 3D layout editor ([#1100](https://github.com/sj-tech-sweden/stockwire-rental/issues/1100)) ([273937e](https://github.com/sj-tech-sweden/stockwire-rental/commit/273937ebc9355d82f2fd589239fcadac0761b768))
* **inventory:** use the calculation field for dimensions, weights and costs ([#1108](https://github.com/sj-tech-sweden/stockwire-rental/issues/1108)) ([86c2563](https://github.com/sj-tech-sweden/stockwire-rental/commit/86c2563937ce0b334ba4e6599e74448d84207351))
* **inventory:** warn in the layout editor when someone else changes the same room ([071f3c1](https://github.com/sj-tech-sweden/stockwire-rental/commit/071f3c181743214d8fe257db15b6551f03a172e3))
* **inventory:** warn in the layout editor when someone else changes the same room ([72ce1d5](https://github.com/sj-tech-sweden/stockwire-rental/commit/72ce1d5fcccab803777f83b02231e89ea7c9d2e8))
* **jobs:** list every external link of a job in one panel ([#1033](https://github.com/sj-tech-sweden/stockwire-rental/issues/1033)) ([a68f8a0](https://github.com/sj-tech-sweden/stockwire-rental/commit/a68f8a06fff193f80635f9984df07b843bc908ba))
* **jobs:** overdue return reminders and charge-back lines ([ec58d0d](https://github.com/sj-tech-sweden/stockwire-rental/commit/ec58d0d8d4371156f37bee2e8c7d27ba645333d9))
* **jobs:** remind about overdue return follow-ups and add charge-back lines ([4f133e0](https://github.com/sj-tech-sweden/stockwire-rental/commit/4f133e0706ac52c8b815cf0b3840bd4c6e0756dc)), refs [#1007](https://github.com/sj-tech-sweden/stockwire-rental/issues/1007)
* **jobs:** return check-in with missing, damaged and quarantine handling ([0430812](https://github.com/sj-tech-sweden/stockwire-rental/commit/0430812204048e78d730c7539f7e412ed5efb030))
* **jobs:** return check-in with missing, damaged and quarantine handling ([40b5727](https://github.com/sj-tech-sweden/stockwire-rental/commit/40b57270a2fd5144383e5bbd55b8674b7cb38d6c))
* **reports:** add warehouse utilisation, payback, idle stock, shrinkage and maintenance reports ([#1084](https://github.com/sj-tech-sweden/stockwire-rental/issues/1084)) ([697d6ed](https://github.com/sj-tech-sweden/stockwire-rental/commit/697d6ed2ebb9d84e74e5eaf37d3cb672f3016f0d))
* **reports:** use the calculation field for report and label layout numbers ([#1109](https://github.com/sj-tech-sweden/stockwire-rental/issues/1109)) ([de43120](https://github.com/sj-tech-sweden/stockwire-rental/commit/de431208631883eaab410734b2f970bc2794baf6))
* **stocktake:** count sub-locations, add things found here, hide rentals and rename scan button ([#1087](https://github.com/sj-tech-sweden/stockwire-rental/issues/1087)) ([0853a82](https://github.com/sj-tech-sweden/stockwire-rental/commit/0853a82acaada0b4dcbae3757f4d3d5abb6fbf43))
* **ui:** add a color picker field for zones and LED mappings ([#1080](https://github.com/sj-tech-sweden/stockwire-rental/issues/1080)) ([d2abbe4](https://github.com/sj-tech-sweden/stockwire-rental/commit/d2abbe41fb296326536d62d7a14ac6005fcd07fa))
* **ui:** show that calculation fields take a sum and add min and max to CalcInput ([a119a64](https://github.com/sj-tech-sweden/stockwire-rental/commit/a119a64ebaa8cfb297bd38d19ed868f3ca9246be))
* **ui:** show that calculation fields take a sum and add min and max to CalcInput ([d1a57b3](https://github.com/sj-tech-sweden/stockwire-rental/commit/d1a57b3f9da5246ef845ca26b623b34cbde4d8d4))
* **ui:** use the calculation field for price and quantity inputs ([#1107](https://github.com/sj-tech-sweden/stockwire-rental/issues/1107)) ([b24028e](https://github.com/sj-tech-sweden/stockwire-rental/commit/b24028ed93d82872beb0c8a808b8e23837ac04ad))
* **ui:** use the calculation field for the remaining number inputs ([#1110](https://github.com/sj-tech-sweden/stockwire-rental/issues/1110)) ([8ba5a97](https://github.com/sj-tech-sweden/stockwire-rental/commit/8ba5a97e454c73f1141311f6cf98e3f03e01cb48))
* **warehouse:** add packing pick list with walk order and LED lighting ([#1023](https://github.com/sj-tech-sweden/stockwire-rental/issues/1023)) ([3412849](https://github.com/sj-tech-sweden/stockwire-rental/commit/341284987133218a7e028122284c6c36aa400a3c))


### Bug Fixes

* **deps:** update dependency boto3 to v1.45.1 ([#1000](https://github.com/sj-tech-sweden/stockwire-rental/issues/1000)) ([a2c5e8a](https://github.com/sj-tech-sweden/stockwire-rental/commit/a2c5e8a1a621b8adbf6347b120baf108547bbb7b))
* **deps:** update dependency boto3 to v1.45.5 ([#1085](https://github.com/sj-tech-sweden/stockwire-rental/issues/1085)) ([6f2eb0e](https://github.com/sj-tech-sweden/stockwire-rental/commit/6f2eb0e1a4e06bb01ef0ffb258b41b90db4a1eeb))
* **deps:** update dependency boto3 to v1.45.6 ([#1113](https://github.com/sj-tech-sweden/stockwire-rental/issues/1113)) ([8f115ff](https://github.com/sj-tech-sweden/stockwire-rental/commit/8f115ffb4baff2674d4dc7798c729d1876640a37))
* **deps:** update dependency fastapi to v0.168.2 ([#1036](https://github.com/sj-tech-sweden/stockwire-rental/issues/1036)) ([5ee1a6b](https://github.com/sj-tech-sweden/stockwire-rental/commit/5ee1a6b47da26fab9cae0a9bbc9d7329fa740575))
* **deps:** update dependency fastapi to v0.168.4 ([#1106](https://github.com/sj-tech-sweden/stockwire-rental/issues/1106)) ([4421d65](https://github.com/sj-tech-sweden/stockwire-rental/commit/4421d655bfa9b1f20f9db6d0e04ed9618d92f9b5))
* **deps:** update dependency python-multipart to v0.0.35 ([#1024](https://github.com/sj-tech-sweden/stockwire-rental/issues/1024)) ([0c8dd2f](https://github.com/sj-tech-sweden/stockwire-rental/commit/0c8dd2fdfdfac37b2da0e267a9d98e098b3e7510))
* **deps:** update dependency python-multipart to v0.0.36 ([#1027](https://github.com/sj-tech-sweden/stockwire-rental/issues/1027)) ([b6146c1](https://github.com/sj-tech-sweden/stockwire-rental/commit/b6146c17fa22bc4df7b182e2b25995b50dbe7f41))
* **deps:** update dependency python-multipart to v0.0.37 ([#1077](https://github.com/sj-tech-sweden/stockwire-rental/issues/1077)) ([f594e3b](https://github.com/sj-tech-sweden/stockwire-rental/commit/f594e3b04150f6ecd896f3b35e4efd972a9d9077))
* **deps:** update dependency ruff to v0.17.8 ([#1040](https://github.com/sj-tech-sweden/stockwire-rental/issues/1040)) ([acd974e](https://github.com/sj-tech-sweden/stockwire-rental/commit/acd974e8a26589af2aeaf6ae07ee051ce4b5410f))
* **deps:** update dependency vue to v3.5.48 ([#1049](https://github.com/sj-tech-sweden/stockwire-rental/issues/1049)) ([fc57ec7](https://github.com/sj-tech-sweden/stockwire-rental/commit/fc57ec7d967122a49d276170562f8000ec8213cf))
* **deps:** update dependency vue-i18n to v11.5.1 ([#996](https://github.com/sj-tech-sweden/stockwire-rental/issues/996)) ([4e0f4a5](https://github.com/sj-tech-sweden/stockwire-rental/commit/4e0f4a5ee1f29ce26df02bea440b4d0450e8b8ff))
* **deps:** update dependency vue-i18n to v11.5.2 ([#1002](https://github.com/sj-tech-sweden/stockwire-rental/issues/1002)) ([784a189](https://github.com/sj-tech-sweden/stockwire-rental/commit/784a18941881dfc031b52c322751cd2a8d98badd))
* **deps:** update dependency vue-i18n to v11.5.3 ([#1111](https://github.com/sj-tech-sweden/stockwire-rental/issues/1111)) ([9e7af27](https://github.com/sj-tech-sweden/stockwire-rental/commit/9e7af27a8fdb6765f0effab9e250717294ec96f8))
* **deps:** update dependency vue-router to v5.7.3 ([#1041](https://github.com/sj-tech-sweden/stockwire-rental/issues/1041)) ([3abb31f](https://github.com/sj-tech-sweden/stockwire-rental/commit/3abb31ffb354ef1336969fbdd1f2dc307385b85c))
* **deps:** update dependency vue-router to v5.7.4 ([#1044](https://github.com/sj-tech-sweden/stockwire-rental/issues/1044)) ([5772377](https://github.com/sj-tech-sweden/stockwire-rental/commit/577237742ae0ee0717f503458ac3a96947ff723b))
* **deps:** update dependency vue-router to v5.7.6 ([#1082](https://github.com/sj-tech-sweden/stockwire-rental/issues/1082)) ([52b5de4](https://github.com/sj-tech-sweden/stockwire-rental/commit/52b5de4700ebc3bc0b49386028a79b3270537080))
* **deps:** update frontend dependencies ([#1017](https://github.com/sj-tech-sweden/stockwire-rental/issues/1017)) ([b26b5bd](https://github.com/sj-tech-sweden/stockwire-rental/commit/b26b5bd4424d9fa172ed848be4d39a5a8e60a817))
* **deps:** update grafana/grafana docker tag to v13.4.1 ([#1116](https://github.com/sj-tech-sweden/stockwire-rental/issues/1116)) ([5076222](https://github.com/sj-tech-sweden/stockwire-rental/commit/5076222b726bf48d9425d4170f0e2f5d106b8609))
* **integrations:** correct the outbound stage labels and import placement ([39bcd68](https://github.com/sj-tech-sweden/stockwire-rental/commit/39bcd685404b5eb919eb84530e7db9101289fda9))
* **integrations:** stop the job code from growing into the company name on Twenty round trips ([#1045](https://github.com/sj-tech-sweden/stockwire-rental/issues/1045)) ([92e9975](https://github.com/sj-tech-sweden/stockwire-rental/commit/92e99750d76aae225c72630d63c4d6c524c37047))
* **inventory:** address review findings for bulk stock ([a7b7f38](https://github.com/sj-tech-sweden/stockwire-rental/commit/a7b7f38664d5e5d4470ac36f142fcc40745743fc))
* **inventory:** allow an outline on stages, trucks and workshops and show the outline tools first ([e9b695b](https://github.com/sj-tech-sweden/stockwire-rental/commit/e9b695b1bfeb8b7f183b4560f408ad0dc124f31b))
* **inventory:** allow an outline on stages, trucks and workshops and show the outline tools first ([52f24d8](https://github.com/sj-tech-sweden/stockwire-rental/commit/52f24d819eb6f9bdca5d7ac4bd96646d0da3dcc6))
* **inventory:** fix the issues found reviewing the 3D layout editor ([2a5d30a](https://github.com/sj-tech-sweden/stockwire-rental/commit/2a5d30a791d8a36c049ac8bb77e5137dfcc78302))
* **inventory:** fix the issues found reviewing the 3D layout editor ([a0e33fa](https://github.com/sj-tech-sweden/stockwire-rental/commit/a0e33fa9c153645f24afcb1ca354861c9d8045ea))
* **inventory:** fix the remaining 3D layout editor review findings ([#1105](https://github.com/sj-tech-sweden/stockwire-rental/issues/1105)) ([1d772d7](https://github.com/sj-tech-sweden/stockwire-rental/commit/1d772d7a5f6be7a8175eadeeb04c3f7d7cd7c862))
* **inventory:** place a top-level location that has no position or size in the layout editor ([7d304cd](https://github.com/sj-tech-sweden/stockwire-rental/commit/7d304cd1ff2f672813146d13159642a30dc9f1b2))
* **inventory:** place a top-level location with no position or size in the layout editor ([2d22e6d](https://github.com/sj-tech-sweden/stockwire-rental/commit/2d22e6dcca5a81ed25e9a4cdaefc47bab6d89a68))
* **inventory:** type the parameters in the 0130 and 0133 backfills for postgres ([#1070](https://github.com/sj-tech-sweden/stockwire-rental/issues/1070)) ([34ea10f](https://github.com/sj-tech-sweden/stockwire-rental/commit/34ea10f73020b1716176654237b67e3b898fe3d5))
* **jobs:** store app job links apart from the Twenty/subrental link ([#999](https://github.com/sj-tech-sweden/stockwire-rental/issues/999)) ([652f376](https://github.com/sj-tech-sweden/stockwire-rental/commit/652f376f8eac027da59fffa4277e73ca71a7372b))
* problems found in the 0.47.0 release review ([#1115](https://github.com/sj-tech-sweden/stockwire-rental/issues/1115)) ([2fb8434](https://github.com/sj-tech-sweden/stockwire-rental/commit/2fb8434861fb817b551378299c8ce3a6a009a056))
* **scan:** fit scan messages on phones and translate scan results ([e3babad](https://github.com/sj-tech-sweden/stockwire-rental/commit/e3babad728850cb96041aafec1bc101c4f7e355d))
* **scan:** keep scan feedback and dialogs within the screen on phones ([fac9e54](https://github.com/sj-tech-sweden/stockwire-rental/commit/fac9e54b8400b4fabc7992f148d2a41870b3e97c))
* **warehouse-leds:** hide the locate buttons where there is no LED to light ([#1073](https://github.com/sj-tech-sweden/stockwire-rental/issues/1073)) ([ef2300f](https://github.com/sj-tech-sweden/stockwire-rental/commit/ef2300fff9fa33558297d51d37cd8f1f661464a2))


### Documentation

* **integrations:** document which system owns which field in each sync ([#1043](https://github.com/sj-tech-sweden/stockwire-rental/issues/1043)) ([cb07aec](https://github.com/sj-tech-sweden/stockwire-rental/commit/cb07aecb79bcc3f3bef9e0bc2f70640a592dbb3c))


### Miscellaneous

* **backend:** replace the deprecated datetime, status and startup APIs ([#1072](https://github.com/sj-tech-sweden/stockwire-rental/issues/1072)) ([94651e4](https://github.com/sj-tech-sweden/stockwire-rental/commit/94651e49ce53a4c072e638b8369657926b1b4701))

## [0.46.0](https://github.com/sj-tech-sweden/stockwire-rental/compare/0.45.0...0.46.0) (2026-12-14)


### Features

* **deps:** update backend dependencies ([#992](https://github.com/sj-tech-sweden/stockwire-rental/issues/992)) ([866c735](https://github.com/sj-tech-sweden/stockwire-rental/commit/866c735e6fe3774ead32bcf6471364165fdf3651))
* **deps:** update frontend dependencies ([#993](https://github.com/sj-tech-sweden/stockwire-rental/issues/993)) ([0a7386e](https://github.com/sj-tech-sweden/stockwire-rental/commit/0a7386ea9302e8d7ff94db4eb4d308d1dbc13b7e))
* venue name search, single venue read, and job external reference for Stagewire ([#994](https://github.com/sj-tech-sweden/stockwire-rental/issues/994)) ([3b5c8c3](https://github.com/sj-tech-sweden/stockwire-rental/commit/3b5c8c32b1c16de47a47a8e59ca39cb4e5273829))


### Bug Fixes

* **deps:** update dependency vue-router to v5.7.1 ([#990](https://github.com/sj-tech-sweden/stockwire-rental/issues/990)) ([0e737f1](https://github.com/sj-tech-sweden/stockwire-rental/commit/0e737f16d598c70753f3ca24e1d927ac691e36b3))

## [0.45.0](https://github.com/sj-tech-sweden/stockwire-rental/compare/0.44.1...0.45.0) (2026-12-11)


### Features

* **deps:** update prom/prometheus docker tag to v3.17.0 ([a3d0f77](https://github.com/sj-tech-sweden/stockwire-rental/commit/a3d0f77ba2155964247c47b6e9ae55d2c8480499))
* **deps:** update prom/prometheus docker tag to v3.17.0 ([ebf0379](https://github.com/sj-tech-sweden/stockwire-rental/commit/ebf0379d403aa2ab4b485ff48a3e3e579a0d4622))
* **scan:** show every location with counts, and where suggested cases are ([0934d9d](https://github.com/sj-tech-sweden/stockwire-rental/commit/0934d9de33df3eb58ce35e4e4035c5e7d93ab235))
* **scan:** show every location with counts, and where suggested cases are ([dc06543](https://github.com/sj-tech-sweden/stockwire-rental/commit/dc06543ee2dd1d7defa25233a211bb3100310ff4))
* **scan:** streamline the scan and job workflow ([#989](https://github.com/sj-tech-sweden/stockwire-rental/issues/989)) ([614e000](https://github.com/sj-tech-sweden/stockwire-rental/commit/614e000fe6edb4ef13a0b0e8f063177700ab5a7f))


### Bug Fixes

* **i18n:** call cases "Case" everywhere in Swedish ([#988](https://github.com/sj-tech-sweden/stockwire-rental/issues/988)) ([75cc7b6](https://github.com/sj-tech-sweden/stockwire-rental/commit/75cc7b621584daaa82ef49327544a2f77ff44d35))
* **jobs:** keep jobs and devices consistent with what is scanned out ([23b86bb](https://github.com/sj-tech-sweden/stockwire-rental/commit/23b86bb6b58a08bf9f164ba868aa0628c49105e2))
* **jobs:** keep jobs and devices consistent with what is scanned out ([a4f9e30](https://github.com/sj-tech-sweden/stockwire-rental/commit/a4f9e30d872ab616f4bab03d860db6a8e039eae0))
* **jobs:** keep scan progress when the job page saves its products ([#986](https://github.com/sj-tech-sweden/stockwire-rental/issues/986)) ([8e0df95](https://github.com/sj-tech-sweden/stockwire-rental/commit/8e0df9511e2a249e37196e1d627e17c51ea94372))
* **scan:** sort locations by where they are and skip devices in cases that are out ([c4934c9](https://github.com/sj-tech-sweden/stockwire-rental/commit/c4934c9e23e6413bead7ab542357c490d6558535))

## [0.44.1](https://github.com/sj-tech-sweden/stockwire-rental/compare/0.44.0...0.44.1) (2026-12-11)


### Bug Fixes

* **db:** queue api requests instead of deadlocking the connection pool ([a05b1d6](https://github.com/sj-tech-sweden/stockwire-rental/commit/a05b1d695d5b03263b6aeca8c0c062fd780ed361))
* **db:** queue api requests instead of deadlocking the connection pool ([9c07bf8](https://github.com/sj-tech-sweden/stockwire-rental/commit/9c07bf8ba65de82d9c4ab96b9f193a5959760c09))
* **deps:** update dependency vue-i18n to v11.4.29 ([#979](https://github.com/sj-tech-sweden/stockwire-rental/issues/979)) ([36c676f](https://github.com/sj-tech-sweden/stockwire-rental/commit/36c676f53a1e2025527cd27a2d68cc013a762375))
* **scan:** use the full width for the pick list on a PC ([6a4f4ce](https://github.com/sj-tech-sweden/stockwire-rental/commit/6a4f4ceff30310bd7dadc9302cf08e165412c9a7))
* **scan:** use the full width for the pick list on a PC ([f2b9251](https://github.com/sj-tech-sweden/stockwire-rental/commit/f2b925190042decd451779b21dd1081809bf5720))

## [0.44.0](https://github.com/sj-tech-sweden/stockwire-rental/compare/0.43.0...0.44.0) (2026-12-11)


### Features

* **deps:** update backend dependencies ([a4f5693](https://github.com/sj-tech-sweden/stockwire-rental/commit/a4f56931e3e78824ee7b932a478078cc0578949a))
* **deps:** update backend dependencies ([3b74b9e](https://github.com/sj-tech-sweden/stockwire-rental/commit/3b74b9e20805339f325370c58988739e6a911a0f))
* **deps:** update frontend dependencies ([#978](https://github.com/sj-tech-sweden/stockwire-rental/issues/978)) ([92bc25a](https://github.com/sj-tech-sweden/stockwire-rental/commit/92bc25afd7bf9c9ab440d7ce7de2135af684a7a7))


### Bug Fixes

* **deps:** update dependency boto3 to v1.44.23 ([#977](https://github.com/sj-tech-sweden/stockwire-rental/issues/977)) ([9a80d83](https://github.com/sj-tech-sweden/stockwire-rental/commit/9a80d83428806a4deb525cb2f4582ec31d1168c4))
* **realtime:** never block requests on slow websocket clients ([8a65d6f](https://github.com/sj-tech-sweden/stockwire-rental/commit/8a65d6f9659bbcdb7d4f87123c85e281cabf80e4))
* **realtime:** never block requests on slow websocket clients ([f31961c](https://github.com/sj-tech-sweden/stockwire-rental/commit/f31961cff93a387baa44acddc62064e0c578d730))
* **scan:** check device status and the real job on scan out and scan in ([d31e956](https://github.com/sj-tech-sweden/stockwire-rental/commit/d31e956bff24eab877b39d2b65409d459c5e2452))
* **scan:** keep saved scans, queue them on bad wifi and fix NFC ([6d8458f](https://github.com/sj-tech-sweden/stockwire-rental/commit/6d8458fca1681537543f803b300f68805409437a))
* **scan:** scan workflow review fixes (status checks, scan-in counting, cases, offline, NFC) ([5ebd2fa](https://github.com/sj-tech-sweden/stockwire-rental/commit/5ebd2fae5704d0360a3dc35af2606bd2c368fa73))


### Performance Improvements

* **scan:** show scan results immediately and refresh only what changed ([#976](https://github.com/sj-tech-sweden/stockwire-rental/issues/976)) ([fc4ecc4](https://github.com/sj-tech-sweden/stockwire-rental/commit/fc4ecc4ddc52e9b268cc0f6d40e26c253cd674b3))

## [0.43.0](https://github.com/sj-tech-sweden/stockwire-rental/compare/0.42.1...0.43.0) (2026-12-10)


### Features

* **deps:** update dependency vue-router to v5.7.0 ([#971](https://github.com/sj-tech-sweden/stockwire-rental/issues/971)) ([30bc0ad](https://github.com/sj-tech-sweden/stockwire-rental/commit/30bc0ad05acb120b675a4e211f52f9515ae32108))


### Bug Fixes

* **scan:** repeated manual picks while packing, and suggested cases as one pick ([#969](https://github.com/sj-tech-sweden/stockwire-rental/issues/969)) ([6d7f574](https://github.com/sj-tech-sweden/stockwire-rental/commit/6d7f5743ca098571467876225373b6856c80e643))

## [0.42.1](https://github.com/sj-tech-sweden/stockwire-rental/compare/0.42.0...0.42.1) (2026-12-10)


### Bug Fixes

* **history:** record API-key edits without a user id ([61b4293](https://github.com/sj-tech-sweden/stockwire-rental/commit/61b42939014b0ba56b5c1e83dd1fe9d4c4087dc9))
* **history:** record API-key edits without a user id ([7a3910c](https://github.com/sj-tech-sweden/stockwire-rental/commit/7a3910c4f8fdabc814d2e46caefd1b533bbd994b))
* **inventory:** never replace loaded products with an empty snapshot ([209cba1](https://github.com/sj-tech-sweden/stockwire-rental/commit/209cba13508a8c9025516c160c724ab84df487f7))
* job projected price ignores daily rates and differs from the quote ([a264846](https://github.com/sj-tech-sweden/stockwire-rental/commit/a264846f7372848a7cd582c55d2dfbd8a589436b))
* **jobs:** price requirements by client price and match the quote ([22eb290](https://github.com/sj-tech-sweden/stockwire-rental/commit/22eb290e71f6a83746a8d4aeac9d2b1a4f925565))
* keep loaded data in jobs/warehouse stores and flush auto-save on navigation ([4c23b3a](https://github.com/sj-tech-sweden/stockwire-rental/commit/4c23b3af59ef234c4b463a6890d669badaced7f5))
* **quotes:** charge the client price for rental lines in the PDF quote ([1fc240c](https://github.com/sj-tech-sweden/stockwire-rental/commit/1fc240c4cffa73c3c550f21ca30db960ffec3eeb))
* **router:** flush auto-save edits on navigation between unnamed routes ([f590f62](https://github.com/sj-tech-sweden/stockwire-rental/commit/f590f62620c7c8e3cb44c45ccff9c305a86db16b))
* **router:** reload into the target page when a lazy page chunk is gone ([fe9cd5c](https://github.com/sj-tech-sweden/stockwire-rental/commit/fe9cd5cd87b036bb551301bdecaf8928de2dc720))
* **stores:** keep loaded and cached data when refreshes or cache writes fail ([be88637](https://github.com/sj-tech-sweden/stockwire-rental/commit/be886375077083dbf5ff062c04ece155edc9fb3e))
* stuck navigation after updates and empty product list ([8bc5d92](https://github.com/sj-tech-sweden/stockwire-rental/commit/8bc5d92d58f88869295702ef7737818b4d8aa4c9))

## [0.42.0](https://github.com/sj-tech-sweden/stockwire-rental/compare/0.41.0...0.42.0) (2026-12-10)


### Features

* **deps:** update backend dependencies ([#940](https://github.com/sj-tech-sweden/stockwire-rental/issues/940)) ([edf868b](https://github.com/sj-tech-sweden/stockwire-rental/commit/edf868bdc27cc45b43e1bedaf3b5f2f991c6f9d3))
* **deps:** update frontend dependencies ([78ff93e](https://github.com/sj-tech-sweden/stockwire-rental/commit/78ff93e19a6be346c8783b3001f6850ee4dba3ba))
* **deps:** update frontend dependencies ([d709cb0](https://github.com/sj-tech-sweden/stockwire-rental/commit/d709cb08c43adcebd52cd784deb01e85a6fd3869))
* **deps:** update grafana/grafana docker tag to v13.4.0 ([#938](https://github.com/sj-tech-sweden/stockwire-rental/issues/938)) ([c67a7b2](https://github.com/sj-tech-sweden/stockwire-rental/commit/c67a7b2ed5da6952e4bed8abf4870292e1f883dc))


### Bug Fixes

* **crew:** cache job crew and apply offline changes optimistically ([0359189](https://github.com/sj-tech-sweden/stockwire-rental/commit/03591896de043d84053ea9602a5e1ef5be002351))
* **crew:** cache job crew and apply offline changes optimistically ([3e2fcd5](https://github.com/sj-tech-sweden/stockwire-rental/commit/3e2fcd558fcb97821df7dd9450720388a2a87626))
* **crew:** make bulk crew requirement save reachable and upsert in place ([7149779](https://github.com/sj-tech-sweden/stockwire-rental/commit/71497792a9f67a947dc4873e915f4663e595befb))
* **crew:** make bulk crew requirement save reachable and upsert in place ([babb633](https://github.com/sj-tech-sweden/stockwire-rental/commit/babb6334c98a6aa6837be45197eda065ea6766f8))
* **crew:** require editor role for crew mutations ([d654452](https://github.com/sj-tech-sweden/stockwire-rental/commit/d65445228a6badd557483ae0c2e088577044c066))
* **crew:** require editor role for crew mutations ([af27772](https://github.com/sj-tech-sweden/stockwire-rental/commit/af2777245d4c0e82eb69f86d9435d8480bbd9990))
* **defects:** queue defect reports, photos and comments while offline ([cf405c1](https://github.com/sj-tech-sweden/stockwire-rental/commit/cf405c10cb7d904cca5cb2e92ef731a673c1baca))
* **defects:** queue defect reports, photos and comments while offline ([c2c1668](https://github.com/sj-tech-sweden/stockwire-rental/commit/c2c16680feb58c5944b1d1596b1776706a512285))
* **deps:** update backend dependencies ([#942](https://github.com/sj-tech-sweden/stockwire-rental/issues/942)) ([5da6f59](https://github.com/sj-tech-sweden/stockwire-rental/commit/5da6f59efad09fa4414b362e578a34762ddf3e59))
* **deps:** update dependency psycopg to v3.3.10 ([#937](https://github.com/sj-tech-sweden/stockwire-rental/issues/937)) ([725fd76](https://github.com/sj-tech-sweden/stockwire-rental/commit/725fd76ed3c1a4cdc640d3778a18db7b0a9b4bb6))
* **i18n:** remove duplicate locale keys and close en/sv parity gaps ([e7f3f28](https://github.com/sj-tech-sweden/stockwire-rental/commit/e7f3f281f8b493050cd13af91657fbd8e91128b4))
* **i18n:** remove duplicate locale keys and close en/sv parity gaps ([51021a0](https://github.com/sj-tech-sweden/stockwire-rental/commit/51021a0cbd1b788e9005404d0f71958f3c1bbe2f))
* **jobs:** keep removed requirements deleted on bulk save ([#947](https://github.com/sj-tech-sweden/stockwire-rental/issues/947)) ([e8905e3](https://github.com/sj-tech-sweden/stockwire-rental/commit/e8905e3b78addd52fb3a78216ce932ae403b26f5))
* **jobs:** keep Stagewire rows and ids in offline requirement saves ([2de2612](https://github.com/sj-tech-sweden/stockwire-rental/commit/2de26123b2998ed6573bdcbbbd0789a811afbf40))
* **jobs:** keep Stagewire rows and ids in offline requirement saves ([4969cf3](https://github.com/sj-tech-sweden/stockwire-rental/commit/4969cf3ee551c39ee385332791b2813818748977))
* **realtime:** emit events for all data-changing endpoints and subscribe to every topic ([258da8e](https://github.com/sj-tech-sweden/stockwire-rental/commit/258da8efcb416a559cb87c9080762daba4c70a95))
* **realtime:** emit events for all data-changing endpoints and subscribe to every topic ([faa3f70](https://github.com/sj-tech-sweden/stockwire-rental/commit/faa3f704e4fb79f936d84b7d8f6963ce5e47da04))
* **security:** require editor/admin role on remaining write endpoints ([7c2665f](https://github.com/sj-tech-sweden/stockwire-rental/commit/7c2665fefda3f68624497b583da1f472c7c3f996))
* **security:** require editor/admin role on remaining write endpoints ([d7c9548](https://github.com/sj-tech-sweden/stockwire-rental/commit/d7c9548588d1461ff99da61a14db3e333718960b))
* **settings:** only accept Stagewire registration for configured instances ([2672c40](https://github.com/sj-tech-sweden/stockwire-rental/commit/2672c401fbe5ee11bef6abb81ea19bff918efd9b))
* **settings:** only accept Stagewire registration for configured instances ([c166735](https://github.com/sj-tech-sweden/stockwire-rental/commit/c166735772915bb3d4f9d9d6f33a39ead6d4eef6))
* **settings:** stop returning stored integration credentials ([b50f29e](https://github.com/sj-tech-sweden/stockwire-rental/commit/b50f29e1a9bde259bcc78238401e6a10750e4c6f))
* **settings:** stop returning stored integration credentials ([891a987](https://github.com/sj-tech-sweden/stockwire-rental/commit/891a98753f062035bc9f1f404c1fec18ebb91bdb))

## [0.41.0](https://github.com/sj-tech-sweden/stockwire-rental/compare/0.40.0...0.41.0) (2026-12-08)


### Features

* **deps:** update backend dependencies ([#932](https://github.com/sj-tech-sweden/stockwire-rental/issues/932)) ([ed903f5](https://github.com/sj-tech-sweden/stockwire-rental/commit/ed903f52f0ee5d35aceea07523965c7aa3dd8cc0))
* **deps:** update dependency uvicorn to v0.56.0 ([#930](https://github.com/sj-tech-sweden/stockwire-rental/issues/930)) ([d5aab7a](https://github.com/sj-tech-sweden/stockwire-rental/commit/d5aab7ab1ea6895c4cd4e793deeed92e04d15f3c))
* **inventory:** bulk edit product owner and open edit dialogs from info dialogs ([#933](https://github.com/sj-tech-sweden/stockwire-rental/issues/933)) ([644ce70](https://github.com/sj-tech-sweden/stockwire-rental/commit/644ce7024ea21a7480df2a32cbb7e1c78391c670))


### Bug Fixes

* **deps:** update dependency icalendar to v7.3.3 ([#934](https://github.com/sj-tech-sweden/stockwire-rental/issues/934)) ([f149d7f](https://github.com/sj-tech-sweden/stockwire-rental/commit/f149d7fc23882fbaab62a4a5c96c1adbcfb369e8))
* **deps:** update dependency vue-i18n to v11.4.27 ([#935](https://github.com/sj-tech-sweden/stockwire-rental/issues/935)) ([6b0a4e1](https://github.com/sj-tech-sweden/stockwire-rental/commit/6b0a4e193c04b5a984ce5a99b86a177c57e0f7e8))
* **inventory:** serialize device auto-save and wire device info dialog actions ([#936](https://github.com/sj-tech-sweden/stockwire-rental/issues/936)) ([972a03b](https://github.com/sj-tech-sweden/stockwire-rental/commit/972a03b9a217ec8b1a2d7dedaa527c44a56416e7))

## [0.40.0](https://github.com/sj-tech-sweden/stockwire-rental/compare/0.39.0...0.40.0) (2026-12-07)


### Features

* **inventory:** fix owner dropdown clicks and add bulk owner edit ([#929](https://github.com/sj-tech-sweden/stockwire-rental/issues/929)) ([21822df](https://github.com/sj-tech-sweden/stockwire-rental/commit/21822df49ee23df541086261ce3483cc30168734))
* **inventory:** surface product images for rental products ([#927](https://github.com/sj-tech-sweden/stockwire-rental/issues/927)) ([51837bd](https://github.com/sj-tech-sweden/stockwire-rental/commit/51837bd6c7969f253934e10a8f1743c46a9db635))

## [0.39.0](https://github.com/sj-tech-sweden/stockwire-rental/compare/0.38.0...0.39.0) (2026-12-07)


### Features

* **deps:** update dependency pypdf to &gt;=7,&lt;7.4 ([#924](https://github.com/sj-tech-sweden/stockwire-rental/issues/924)) ([6cd6ae2](https://github.com/sj-tech-sweden/stockwire-rental/commit/6cd6ae231bb9f57ef85d183731db5a7446fd7842))
* **ownership:** equipment ownership tracking + device custom fields ([#908](https://github.com/sj-tech-sweden/stockwire-rental/issues/908)) ([#922](https://github.com/sj-tech-sweden/stockwire-rental/issues/922)) ([dfee45f](https://github.com/sj-tech-sweden/stockwire-rental/commit/dfee45fbdcd64c0c656036525f58bc89a77ff509))
* **warehouse:** dashboard, packing mode, paired displays and presets ([#926](https://github.com/sj-tech-sweden/stockwire-rental/issues/926)) ([8a5f3f5](https://github.com/sj-tech-sweden/stockwire-rental/commit/8a5f3f5ccc80984aa28209998979235f4effd65c))


### Bug Fixes

* **autosave:** preserve in-flight edits when a new record gets its id ([#925](https://github.com/sj-tech-sweden/stockwire-rental/issues/925)) ([aed367c](https://github.com/sj-tech-sweden/stockwire-rental/commit/aed367c670b83c5f750ad694e632a16930f28a97))
* **deps:** update dependency vue-i18n to v11.4.26 ([#923](https://github.com/sj-tech-sweden/stockwire-rental/issues/923)) ([c231cef](https://github.com/sj-tech-sweden/stockwire-rental/commit/c231cef63f461995090df1bf154c908fbab4d0a8))


### Miscellaneous

* **infra:** persist backend uploads via named volume and document it ([#920](https://github.com/sj-tech-sweden/stockwire-rental/issues/920)) ([95a96c2](https://github.com/sj-tech-sweden/stockwire-rental/commit/95a96c2a52eccd24ac30418b9bfa6276c22cd54a))

## [0.38.0](https://github.com/sj-tech-sweden/stockwire-rental/compare/0.37.0...0.38.0) (2026-12-05)


### Features

* **deps:** update backend dependencies ([#917](https://github.com/sj-tech-sweden/stockwire-rental/issues/917)) ([bbb831d](https://github.com/sj-tech-sweden/stockwire-rental/commit/bbb831de7a0060fa093e955f265c07e2cb00a08e))
* **inventory:** add vertical dispersion and sensitivity to speaker specs ([#915](https://github.com/sj-tech-sweden/stockwire-rental/issues/915)) ([5372ff6](https://github.com/sj-tech-sweden/stockwire-rental/commit/5372ff6f7e815a827dff855ef643b52f962a345c))


### Bug Fixes

* **deps:** update backend dependencies ([#913](https://github.com/sj-tech-sweden/stockwire-rental/issues/913)) ([930ee94](https://github.com/sj-tech-sweden/stockwire-rental/commit/930ee940b88a67472a2318070e487ed6f3697e15))
* **deps:** update dependency fake-indexeddb to v6.2.9 ([#916](https://github.com/sj-tech-sweden/stockwire-rental/issues/916)) ([5649e04](https://github.com/sj-tech-sweden/stockwire-rental/commit/5649e04631745fe89312d1fa052ff7ac912f3697))
* **deps:** update dependency fastapi to v0.165.2 ([#919](https://github.com/sj-tech-sweden/stockwire-rental/issues/919)) ([91a9b52](https://github.com/sj-tech-sweden/stockwire-rental/commit/91a9b521da59d33ca5bee0020518969ca4d5e9ee))

## [0.37.0](https://github.com/sj-tech-sweden/stockwire-rental/compare/0.36.0...0.37.0) (2026-12-03)


### Features

* **deps:** update backend dependencies ([#912](https://github.com/sj-tech-sweden/stockwire-rental/issues/912)) ([407c8a8](https://github.com/sj-tech-sweden/stockwire-rental/commit/407c8a87ba18450def506bc6cfb5c4bea8567342))
* **deps:** update dependency axios to v1.22.0 ([#906](https://github.com/sj-tech-sweden/stockwire-rental/issues/906)) ([32e9a00](https://github.com/sj-tech-sweden/stockwire-rental/commit/32e9a009931fd20936009cd51d364d4cfd8a30f3))
* **inventory:** searchable product, location and case dropdowns in device dialogs ([#910](https://github.com/sj-tech-sweden/stockwire-rental/issues/910)) ([81282d5](https://github.com/sj-tech-sweden/stockwire-rental/commit/81282d5295dff88fc19f29d27c0a89c09dfd45b3))


### Bug Fixes

* **deps:** update dependency boto3 to v1.44.18 ([#905](https://github.com/sj-tech-sweden/stockwire-rental/issues/905)) ([cd71962](https://github.com/sj-tech-sweden/stockwire-rental/commit/cd7196245886a63906284db19b598f8276d06dc5))
* **deps:** update dependency vue to v3.5.47 ([#911](https://github.com/sj-tech-sweden/stockwire-rental/issues/911)) ([e47a76e](https://github.com/sj-tech-sweden/stockwire-rental/commit/e47a76eb2998393d5a79c77e9401fe31b07e89f5))
* **inventory:** autosave specs, brand, vendors and other untracked fields ([#909](https://github.com/sj-tech-sweden/stockwire-rental/issues/909)) ([fa2686f](https://github.com/sj-tech-sweden/stockwire-rental/commit/fa2686f6a4bd2fdb7b4ced9769facaaa6af93526))

## [0.36.0](https://github.com/sj-tech-sweden/stockwire-rental/compare/0.35.0...0.36.0) (2026-12-02)


### Features

* **deps:** update dependency openai to &gt;=3.62.2,&lt;3.63.0 ([#898](https://github.com/sj-tech-sweden/stockwire-rental/issues/898)) ([7bd970c](https://github.com/sj-tech-sweden/stockwire-rental/commit/7bd970c2e08d830ec64ef8d198e3174037c5ed84))
* **inventory:** dSnake link role, cable limit and device class on products ([#903](https://github.com/sj-tech-sweden/stockwire-rental/issues/903)) ([c41a1d1](https://github.com/sj-tech-sweden/stockwire-rental/commit/c41a1d1fd159d84eb282973919690bf53f39ab31))


### Bug Fixes

* **deps:** update dependency @vitejs/plugin-vue to v6.1.1 ([#899](https://github.com/sj-tech-sweden/stockwire-rental/issues/899)) ([e926f6d](https://github.com/sj-tech-sweden/stockwire-rental/commit/e926f6dc332455f7e8dbc76eb796624e2049b748))
* **deps:** update dependency vue-i18n to v11.4.25 ([#902](https://github.com/sj-tech-sweden/stockwire-rental/issues/902)) ([4c12f47](https://github.com/sj-tech-sweden/stockwire-rental/commit/4c12f476dd9209be0062a82da3926b6644ef9a38))
* **deps:** update dependency vue-router to v5.6.1 ([#904](https://github.com/sj-tech-sweden/stockwire-rental/issues/904)) ([dc495fc](https://github.com/sj-tech-sweden/stockwire-rental/commit/dc495fc90d232b4a0884025e33856025c7776426))


### Miscellaneous

* **deps:** bump the npm_and_yarn group across 2 directories with 1 update ([#897](https://github.com/sj-tech-sweden/stockwire-rental/issues/897)) ([9a3291a](https://github.com/sj-tech-sweden/stockwire-rental/commit/9a3291ad054a2c1dad824d789df5c1d680622f4d))

## [0.35.0](https://github.com/sj-tech-sweden/stockwire-rental/compare/0.34.0...0.35.0) (2026-12-01)


### Features

* **autosave:** auto-save with undo/redo and persisted edit history ([#879](https://github.com/sj-tech-sweden/stockwire-rental/issues/879)) ([995067a](https://github.com/sj-tech-sweden/stockwire-rental/commit/995067ab3c66e987d304506802a8e4a9febba626))
* **cases:** add prepacked case suggestions and reclaimable excess ([#887](https://github.com/sj-tech-sweden/stockwire-rental/issues/887)) ([c994636](https://github.com/sj-tech-sweden/stockwire-rental/commit/c9946360f81e3a3745d89c8346f2aa15afe69e25))
* **deps:** update dependency @vitejs/plugin-vue to v6.1.0 ([#888](https://github.com/sj-tech-sweden/stockwire-rental/issues/888)) ([68b10ae](https://github.com/sj-tech-sweden/stockwire-rental/commit/68b10aed6f4ba7e6b67a21c63e875735e07b170e))
* **deps:** update dependency openai to &gt;=3.61.0,&lt;3.62.0 ([#883](https://github.com/sj-tech-sweden/stockwire-rental/issues/883)) ([7d84193](https://github.com/sj-tech-sweden/stockwire-rental/commit/7d84193d9ff8a5ecacda47102a91aef8a19751ab))
* **deps:** update dependency vue-router to v5.6.0 ([#884](https://github.com/sj-tech-sweden/stockwire-rental/issues/884)) ([461a4c0](https://github.com/sj-tech-sweden/stockwire-rental/commit/461a4c0664b5a7405c08a611bd4eb8488d2463cd))
* **infra:** add reusable Postgres major-version upgrade tooling ([#882](https://github.com/sj-tech-sweden/stockwire-rental/issues/882)) ([268f5a0](https://github.com/sj-tech-sweden/stockwire-rental/commit/268f5a0ab95893e8bb49939cd2579c527a60ca8e))
* **inventory:** add structured video specs for stagewire ([#881](https://github.com/sj-tech-sweden/stockwire-rental/issues/881)) ([22e0a96](https://github.com/sj-tech-sweden/stockwire-rental/commit/22e0a962fe72aff3bd82b20d289f0e2a28e9cb59))
* **partners:** add invite-code pairing and product matching between instances ([b13d8b8](https://github.com/sj-tech-sweden/stockwire-rental/commit/b13d8b8a68eb73fd82709d16fc0532ffbe1c6cce))
* **partners:** add invite-code pairing and product matching between instances ([288a70d](https://github.com/sj-tech-sweden/stockwire-rental/commit/288a70d67919aaa48d48793497fcc6664490108f))
* **partners:** add link health status and one-switch subrenting setup ([07c4b69](https://github.com/sj-tech-sweden/stockwire-rental/commit/07c4b692f23c275f6c70e0bfe252fb73aff923aa))
* **partners:** add periodic rental catalog sync for stockwire partners ([#893](https://github.com/sj-tech-sweden/stockwire-rental/issues/893)) ([58f77cb](https://github.com/sj-tech-sweden/stockwire-rental/commit/58f77cbc407269ac46eb6900480df3a104abd6d7))
* **partners:** sync partner catalog as rental products and preview partner availability ([4d5b0d8](https://github.com/sj-tech-sweden/stockwire-rental/commit/4d5b0d8c939ed799f05876ac6a9874825584b74d))
* **partners:** sync partner catalog as rental products and preview partner availability ([5fe41a2](https://github.com/sj-tech-sweden/stockwire-rental/commit/5fe41a2785df751c0d51f6389eea611db4700c3e))
* **subrentals:** add partner subrental requests and shortage detection ([#889](https://github.com/sj-tech-sweden/stockwire-rental/issues/889)) ([9a1045a](https://github.com/sj-tech-sweden/stockwire-rental/commit/9a1045a3385a1bde288ad4e9dfe3d293578dcac5))


### Bug Fixes

* **deps:** update dependency boto3 to v1.44.15 ([#878](https://github.com/sj-tech-sweden/stockwire-rental/issues/878)) ([4b98c6e](https://github.com/sj-tech-sweden/stockwire-rental/commit/4b98c6e53458d8e660f25820a4ad1dc68018acd9))
* **deps:** update dependency boto3 to v1.44.16 ([#885](https://github.com/sj-tech-sweden/stockwire-rental/issues/885)) ([39b2e47](https://github.com/sj-tech-sweden/stockwire-rental/commit/39b2e47fb864116be0915f0b66fc970a9c569586))
* **deps:** update dependency boto3 to v1.44.17 ([#895](https://github.com/sj-tech-sweden/stockwire-rental/issues/895)) ([1f4eb4f](https://github.com/sj-tech-sweden/stockwire-rental/commit/1f4eb4f946499cb09280b7124f67b10d2b4a9281))
* **deps:** update frontend dependencies to v1.65.2 ([#896](https://github.com/sj-tech-sweden/stockwire-rental/issues/896)) ([b434497](https://github.com/sj-tech-sweden/stockwire-rental/commit/b43449724746a68528503755dec4a76223844854))


### Miscellaneous

* **deps:** bump the npm_and_yarn group across 2 directories with 1 update ([#886](https://github.com/sj-tech-sweden/stockwire-rental/issues/886)) ([e958e15](https://github.com/sj-tech-sweden/stockwire-rental/commit/e958e154af01b5892bc6ef1235eef39f9fdabee9))

## [0.34.0](https://github.com/sj-tech-sweden/stockwire-rental/compare/0.33.0...0.34.0) (2026-11-29)


### ⚠ BREAKING CHANGES

* **deps:** Update postgres Docker tag to v19 ([#851](https://github.com/sj-tech-sweden/stockwire-rental/issues/851))
* **deps:** Update postgres Docker tag to v19 ([#849](https://github.com/sj-tech-sweden/stockwire-rental/issues/849))

### Features

* **deps:** update dependency fastapi to v0.165.0 ([#842](https://github.com/sj-tech-sweden/stockwire-rental/issues/842)) ([5e68e90](https://github.com/sj-tech-sweden/stockwire-rental/commit/5e68e901906b0e567689e585bd0c7643875f9d42))
* **deps:** update dependency httpx to v0.29.0 ([#864](https://github.com/sj-tech-sweden/stockwire-rental/issues/864)) ([048b876](https://github.com/sj-tech-sweden/stockwire-rental/commit/048b876e3c6eccd95bf6c391ee5efedfd4da62c6))
* **deps:** update dependency openai to &gt;=3.57.0,&lt;3.58.0 ([#847](https://github.com/sj-tech-sweden/stockwire-rental/issues/847)) ([aaef008](https://github.com/sj-tech-sweden/stockwire-rental/commit/aaef008d1b7fb87ba0a500c06ccad84605847ebb))
* **deps:** update dependency openai to &gt;=3.58.0,&lt;3.59.0 ([#855](https://github.com/sj-tech-sweden/stockwire-rental/issues/855)) ([600d71f](https://github.com/sj-tech-sweden/stockwire-rental/commit/600d71fd681b8f4dd346d9d17535354f164036c1))
* **deps:** update dependency openai to &gt;=3.59.0,&lt;3.60.0 ([#859](https://github.com/sj-tech-sweden/stockwire-rental/issues/859)) ([8c9630e](https://github.com/sj-tech-sweden/stockwire-rental/commit/8c9630e72d583ca6c936297ee966eb194ac092f5))
* **deps:** update dependency openai to &gt;=3.60.0,&lt;3.61.0 ([#863](https://github.com/sj-tech-sweden/stockwire-rental/issues/863)) ([46cce7a](https://github.com/sj-tech-sweden/stockwire-rental/commit/46cce7adcbc5529d797a97e9372b34f39df6ac24))
* **deps:** update dependency passlib to v1.9.5 ([#853](https://github.com/sj-tech-sweden/stockwire-rental/issues/853)) ([c9ab4a5](https://github.com/sj-tech-sweden/stockwire-rental/commit/c9ab4a5a6eaf2828acd9a03646f8179fe894f845))
* **deps:** update dependency pypdf to &gt;=7,&lt;7.3 ([#865](https://github.com/sj-tech-sweden/stockwire-rental/issues/865)) ([f5c7654](https://github.com/sj-tech-sweden/stockwire-rental/commit/f5c7654983cdaeef9b8b01b5c4e9a9c354a5e488))
* **deps:** update dependency redis to v8.2.0 ([#854](https://github.com/sj-tech-sweden/stockwire-rental/issues/854)) ([2a34612](https://github.com/sj-tech-sweden/stockwire-rental/commit/2a34612ed73306407243eddc321d233df8c34f4a))
* **deps:** update dependency uvicorn to v0.55.0 ([#868](https://github.com/sj-tech-sweden/stockwire-rental/issues/868)) ([97af790](https://github.com/sj-tech-sweden/stockwire-rental/commit/97af79058da95e8c3cf7e63e187aebabfea3b79c))
* **deps:** update frontend dependencies ([#866](https://github.com/sj-tech-sweden/stockwire-rental/issues/866)) ([731171a](https://github.com/sj-tech-sweden/stockwire-rental/commit/731171a7c850e1e8fef8ca3acee01fddd632353c))
* **deps:** Update postgres Docker tag to v19 ([#849](https://github.com/sj-tech-sweden/stockwire-rental/issues/849)) ([c9da4a8](https://github.com/sj-tech-sweden/stockwire-rental/commit/c9da4a8db169a16e4aff6598e8d9da89e15b7be5))
* **deps:** Update postgres Docker tag to v19 ([#851](https://github.com/sj-tech-sweden/stockwire-rental/issues/851)) ([bbf0405](https://github.com/sj-tech-sweden/stockwire-rental/commit/bbf0405993ca4eb751b8bfb5c9492226ed04525a))


### Bug Fixes

* **deps:** update dependency boto3 to v1.44.10 ([#856](https://github.com/sj-tech-sweden/stockwire-rental/issues/856)) ([b192489](https://github.com/sj-tech-sweden/stockwire-rental/commit/b192489cc1b8da7aae083890af906ebd676290c4))
* **deps:** update dependency boto3 to v1.44.11 ([#857](https://github.com/sj-tech-sweden/stockwire-rental/issues/857)) ([695ad22](https://github.com/sj-tech-sweden/stockwire-rental/commit/695ad223ec5799cf231741cdb9494395f0ea4f87))
* **deps:** update dependency boto3 to v1.44.12 ([#861](https://github.com/sj-tech-sweden/stockwire-rental/issues/861)) ([1d6fccf](https://github.com/sj-tech-sweden/stockwire-rental/commit/1d6fccfaeb4ab1553582f475fe7d3275f80b2174))
* **deps:** update dependency boto3 to v1.44.13 ([#867](https://github.com/sj-tech-sweden/stockwire-rental/issues/867)) ([1f1bd22](https://github.com/sj-tech-sweden/stockwire-rental/commit/1f1bd22e45d3b1eddb683dcfd7fbc7aa8234c3ab))
* **deps:** update dependency boto3 to v1.44.6 ([#841](https://github.com/sj-tech-sweden/stockwire-rental/issues/841)) ([1dc2407](https://github.com/sj-tech-sweden/stockwire-rental/commit/1dc2407ffa09b81131902079ecf62e5b5071e822))
* **deps:** update dependency boto3 to v1.44.9 ([#846](https://github.com/sj-tech-sweden/stockwire-rental/issues/846)) ([d60e85a](https://github.com/sj-tech-sweden/stockwire-rental/commit/d60e85abf5c7c89aea8c21b06456f1d7b1007952))
* **deps:** update dependency icalendar to v7.3.2 ([#850](https://github.com/sj-tech-sweden/stockwire-rental/issues/850)) ([64c2fcb](https://github.com/sj-tech-sweden/stockwire-rental/commit/64c2fcb0074eff6ceb3c43ae85b229b4b0d62ffb))
* **deps:** update dependency quasar to v2.35.6 ([#852](https://github.com/sj-tech-sweden/stockwire-rental/issues/852)) ([319d2d2](https://github.com/sj-tech-sweden/stockwire-rental/commit/319d2d23a57d259888c5161ddd17ec60616b46a6))
* **deps:** update dependency ruff to v0.17.6 ([#845](https://github.com/sj-tech-sweden/stockwire-rental/issues/845)) ([010d895](https://github.com/sj-tech-sweden/stockwire-rental/commit/010d895ab2667003cc87d1b36bf74116a61d722d))
* **deps:** update dependency vitest to v5.1.2 ([#860](https://github.com/sj-tech-sweden/stockwire-rental/issues/860)) ([3b8b99f](https://github.com/sj-tech-sweden/stockwire-rental/commit/3b8b99fc23f5b059257a9bea745628df9d3f8202))
* **deps:** update dependency vue to v3.5.46 ([#848](https://github.com/sj-tech-sweden/stockwire-rental/issues/848)) ([c8b2c4c](https://github.com/sj-tech-sweden/stockwire-rental/commit/c8b2c4c87a66e056c231288bfcfe69708ef7923e))
* **deps:** update dependency vue-i18n to v11.4.23 ([#844](https://github.com/sj-tech-sweden/stockwire-rental/issues/844)) ([07d9249](https://github.com/sj-tech-sweden/stockwire-rental/commit/07d9249bbb420439d9506f48b5d1c34417667fbe))
* **deps:** update dependency vue-i18n to v11.4.24 ([#862](https://github.com/sj-tech-sweden/stockwire-rental/issues/862)) ([218188e](https://github.com/sj-tech-sweden/stockwire-rental/commit/218188e44083bed16ec472876d15409d84e96d42))
* **deps:** update grafana/grafana docker tag to v13.3.2 ([#858](https://github.com/sj-tech-sweden/stockwire-rental/issues/858)) ([4f44a12](https://github.com/sj-tech-sweden/stockwire-rental/commit/4f44a12fba8fa27109537d101b5fb31e2b20a11a))
* **jobs:** keep integration requirements on stale bulk saves ([#869](https://github.com/sj-tech-sweden/stockwire-rental/issues/869)) ([820f45c](https://github.com/sj-tech-sweden/stockwire-rental/commit/820f45c6172c55cdf8729d210d026912c2f03abe))

## [0.33.0](https://github.com/sj-tech-sweden/stockwire-rental/compare/0.32.0...0.33.0) (2026-11-18)


### Features

* **deps:** update dependency fastapi to v0.164.0 ([#840](https://github.com/sj-tech-sweden/stockwire-rental/issues/840)) ([ddac430](https://github.com/sj-tech-sweden/stockwire-rental/commit/ddac430f0a3533365c9099f58eefeb5fdbd7918e))
* **deps:** update dependency openai to &gt;=3.53.0,&lt;3.54.0 ([#834](https://github.com/sj-tech-sweden/stockwire-rental/issues/834)) ([7f32d42](https://github.com/sj-tech-sweden/stockwire-rental/commit/7f32d4209974aeff6cb3056cb524240f2ac89a00))
* **deps:** update dependency openai to &gt;=3.54.0,&lt;3.55.0 ([#836](https://github.com/sj-tech-sweden/stockwire-rental/issues/836)) ([b0266b2](https://github.com/sj-tech-sweden/stockwire-rental/commit/b0266b2f400fe8c7d581f5d652eeb2f9bcd60997))
* **deps:** update dependency openai to &gt;=3.55.0,&lt;3.56.0 ([#839](https://github.com/sj-tech-sweden/stockwire-rental/issues/839)) ([78dfbdb](https://github.com/sj-tech-sweden/stockwire-rental/commit/78dfbdbe51dba91c90d2b825177c24d46d246fd5))
* **inventory:** model digital stageboxes with structured digital I/O (R1-R5) ([#837](https://github.com/sj-tech-sweden/stockwire-rental/issues/837)) ([6b97cb3](https://github.com/sj-tech-sweden/stockwire-rental/commit/6b97cb3e62b47c04a0111b51f1ee0481b5f3017f))


### Bug Fixes

* **deps:** update dependency boto3 to v1.44.5 ([#835](https://github.com/sj-tech-sweden/stockwire-rental/issues/835)) ([408252e](https://github.com/sj-tech-sweden/stockwire-rental/commit/408252e512c9a4c98d5457fd7f4e1e86b645824e))
* **deps:** update dependency fastapi to v0.163.2 ([#833](https://github.com/sj-tech-sweden/stockwire-rental/issues/833)) ([99a4687](https://github.com/sj-tech-sweden/stockwire-rental/commit/99a4687347522ec2ddda9d13dd80229b0846c1a4))
* **deps:** update dependency vitest to v5.1.1 ([#838](https://github.com/sj-tech-sweden/stockwire-rental/issues/838)) ([f88cc40](https://github.com/sj-tech-sweden/stockwire-rental/commit/f88cc40acead1ef2355b83d81770fc12c713ab49))
* **deps:** update dependency vue-i18n to v11.4.22 ([#831](https://github.com/sj-tech-sweden/stockwire-rental/issues/831)) ([eb01f66](https://github.com/sj-tech-sweden/stockwire-rental/commit/eb01f66f1183898a8fa3f0a6ed3c92e33292fc88))

## [0.32.0](https://github.com/sj-tech-sweden/stockwire-rental/compare/0.31.0...0.32.0) (2026-11-17)


### Features

* **deps:** update dependency openai to &gt;=3.52.0,&lt;3.53.0 ([#826](https://github.com/sj-tech-sweden/stockwire-rental/issues/826)) ([da67a16](https://github.com/sj-tech-sweden/stockwire-rental/commit/da67a1689ce3f9f0e048d46dc79fd4356e109931))
* **help:** add localized in-app Help center (EN/SV) ([#828](https://github.com/sj-tech-sweden/stockwire-rental/issues/828)) ([35a2a5e](https://github.com/sj-tech-sweden/stockwire-rental/commit/35a2a5eb691e5defa6533e566ef927c4b22294e7))
* **help:** interactive click-through walkthrough tours ([#829](https://github.com/sj-tech-sweden/stockwire-rental/issues/829)) ([8aa6fac](https://github.com/sj-tech-sweden/stockwire-rental/commit/8aa6fac8d1bf1423a5db921eac07b8a16c52e4fa))


### Bug Fixes

* **deps:** update dependency boto3 to v1.44.4 ([#823](https://github.com/sj-tech-sweden/stockwire-rental/issues/823)) ([1f9ea8e](https://github.com/sj-tech-sweden/stockwire-rental/commit/1f9ea8ebd7112cc21c5ef9b6582c2b8ea2d3e447))
* **deps:** update dependency quasar to v2.35.5 ([#830](https://github.com/sj-tech-sweden/stockwire-rental/issues/830)) ([445b822](https://github.com/sj-tech-sweden/stockwire-rental/commit/445b8227dc605d0d450c43f173b4914de15aa0bd))
* **deps:** update dependency sqlalchemy to v2.1.9 ([#824](https://github.com/sj-tech-sweden/stockwire-rental/issues/824)) ([1a14e58](https://github.com/sj-tech-sweden/stockwire-rental/commit/1a14e5897ae09bfbe99efc8a5caf3bc2f42e4ed5))
* **deps:** update dependency vue-i18n to v11.4.21 ([#827](https://github.com/sj-tech-sweden/stockwire-rental/issues/827)) ([a971d9e](https://github.com/sj-tech-sweden/stockwire-rental/commit/a971d9ed5fcb1ba99ab66b8bd2e68b339f2ccb7e))

## [0.31.0](https://github.com/sj-tech-sweden/stockwire-rental/compare/0.30.0...0.31.0) (2026-11-16)


### Features

* **auth:** wire offline queueing and realtime sync for user-management ([#817](https://github.com/sj-tech-sweden/stockwire-rental/issues/817)) ([0c347b9](https://github.com/sj-tech-sweden/stockwire-rental/commit/0c347b93a56240fbba91719cb77b45fc60569603))
* **calendar_feeds:** wire offline queueing and realtime sync ([#808](https://github.com/sj-tech-sweden/stockwire-rental/issues/808)) ([#820](https://github.com/sj-tech-sweden/stockwire-rental/issues/820)) ([a004b81](https://github.com/sj-tech-sweden/stockwire-rental/commit/a004b81e55c423c63e60b166be8174c90c6291c2))
* **crew:** create skill and certification types inline from profile page ([#792](https://github.com/sj-tech-sweden/stockwire-rental/issues/792)) ([7401d84](https://github.com/sj-tech-sweden/stockwire-rental/commit/7401d84f48a982fcb36778879cb87a9071e57b92))
* **crew:** wire offline queueing and realtime sync ([#810](https://github.com/sj-tech-sweden/stockwire-rental/issues/810)) ([02e8086](https://github.com/sj-tech-sweden/stockwire-rental/commit/02e80864e10cec9ec884978e256193e4905b184e))
* **finance:** wire offline queueing and realtime sync ([#816](https://github.com/sj-tech-sweden/stockwire-rental/issues/816)) ([712b462](https://github.com/sj-tech-sweden/stockwire-rental/commit/712b4620e05e9e44b7839a9192c16a0e85f7de2c))
* **inventory:** single product/device delete from edit and info dialogs ([#795](https://github.com/sj-tech-sweden/stockwire-rental/issues/795)) ([4d699d8](https://github.com/sj-tech-sweden/stockwire-rental/commit/4d699d8139aa27902823895ab8c4c690687f63e2))
* **notifications:** wire offline queueing and realtime sync ([#815](https://github.com/sj-tech-sweden/stockwire-rental/issues/815)) ([f9364ca](https://github.com/sj-tech-sweden/stockwire-rental/commit/f9364caf48e721f6ef4ae677734e54074c381f64))
* **purchasing:** wire offline queueing and realtime sync for purchasing domain ([#811](https://github.com/sj-tech-sweden/stockwire-rental/issues/811)) ([0a259a4](https://github.com/sj-tech-sweden/stockwire-rental/commit/0a259a49f3f3ce3b40bbf14bdb2d9c857f8a429a))
* **quotes:** wire offline queueing and realtime sync ([#818](https://github.com/sj-tech-sweden/stockwire-rental/issues/818)) ([6350802](https://github.com/sj-tech-sweden/stockwire-rental/commit/635080284162f4fbb3f6ac43ef809eeb0c8d5867))
* **reports:** wire offline queueing and realtime sync ([#819](https://github.com/sj-tech-sweden/stockwire-rental/issues/819)) ([6e5756c](https://github.com/sj-tech-sweden/stockwire-rental/commit/6e5756c927eede76ec1e0f76d335ceabfceab243))
* **route_planner:** wire offline queueing and realtime sync ([#812](https://github.com/sj-tech-sweden/stockwire-rental/issues/812)) ([83d7b56](https://github.com/sj-tech-sweden/stockwire-rental/commit/83d7b5670e4672b76f59f8b0ebdcb1557574b096))
* **storage:** wire offline queueing and realtime sync ([#809](https://github.com/sj-tech-sweden/stockwire-rental/issues/809)) ([#821](https://github.com/sj-tech-sweden/stockwire-rental/issues/821)) ([ca67684](https://github.com/sj-tech-sweden/stockwire-rental/commit/ca67684b6692a4ab7779dcf6a0a60d29e29339c9))
* **warehouse_leds:** wire offline queueing and realtime sync ([#814](https://github.com/sj-tech-sweden/stockwire-rental/issues/814)) ([5cfc3cc](https://github.com/sj-tech-sweden/stockwire-rental/commit/5cfc3ccca7b8fd67cf2e797b30f526a886480cae))


### Bug Fixes

* **ci:** link PR screenshots to workflow run instead of 404 artifact path ([#794](https://github.com/sj-tech-sweden/stockwire-rental/issues/794)) ([21c5d25](https://github.com/sj-tech-sweden/stockwire-rental/commit/21c5d255f42346be401d67fe7e914671b0523b55))
* **deps:** update dependency python-multipart to v0.0.34 ([#798](https://github.com/sj-tech-sweden/stockwire-rental/issues/798)) ([9a5b97a](https://github.com/sj-tech-sweden/stockwire-rental/commit/9a5b97a322a109b2e659db59ce3d14b42ea53bc0))
* **renovate:** correct invalid matchManagers value (pyproject -&gt; pep621) ([#822](https://github.com/sj-tech-sweden/stockwire-rental/issues/822)) ([83a352c](https://github.com/sj-tech-sweden/stockwire-rental/commit/83a352c0a327383c99b11e82ee6f972313b53722))


### Documentation

* **guidelines:** add Offline mode and realtime sync section to AGENTS.md ([#796](https://github.com/sj-tech-sweden/stockwire-rental/issues/796)) ([8d901d3](https://github.com/sj-tech-sweden/stockwire-rental/commit/8d901d3a20103262d511e9bad2f34722756536a3))

## [0.30.0](https://github.com/sj-tech-sweden/stockwire-rental/compare/0.29.0...0.30.0) (2026-11-15)


### Features

* **deps:** update dependency email-validator to v2.4.0 ([#786](https://github.com/sj-tech-sweden/stockwire-rental/issues/786)) ([54a52d9](https://github.com/sj-tech-sweden/stockwire-rental/commit/54a52d99fe209cd80852afdc635233f0c2fad621))
* **jobs:** auto-generate job code and avoid quote load errors on new jobs ([#789](https://github.com/sj-tech-sweden/stockwire-rental/issues/789)) ([2f3149d](https://github.com/sj-tech-sweden/stockwire-rental/commit/2f3149d837bf91e7c619019961e6bcefa3926548))
* **mixer-spec:** fixed_buses for fixed-aux digital consoles (Qu-16, ...) ([#790](https://github.com/sj-tech-sweden/stockwire-rental/issues/790)) ([3c9c5ec](https://github.com/sj-tech-sweden/stockwire-rental/commit/3c9c5ec5a6b2cbb77d8ae4875e7654e102604a5c))


### Bug Fixes

* **deps:** update dependency fastapi to v0.163.1 ([#788](https://github.com/sj-tech-sweden/stockwire-rental/issues/788)) ([07d664b](https://github.com/sj-tech-sweden/stockwire-rental/commit/07d664b81f73f7369bcdb3d276fb0b708d2857e3))
* **jobs:** keep job code on one line in detail header ([#785](https://github.com/sj-tech-sweden/stockwire-rental/issues/785)) ([58456d0](https://github.com/sj-tech-sweden/stockwire-rental/commit/58456d0f35aa2d9a06d4523444aebe4d653293cf))

## [0.29.0](https://github.com/sj-tech-sweden/stockwire-rental/compare/0.28.0...0.29.0) (2026-11-14)


### Features

* **deps:** update dependency fastapi to v0.163.0 ([#783](https://github.com/sj-tech-sweden/stockwire-rental/issues/783)) ([40feae9](https://github.com/sj-tech-sweden/stockwire-rental/commit/40feae931287869c99c6d7b472485c5942de6b65))


### Bug Fixes

* **settings:** document stagewire deeplink backend 302 behaviour ([#782](https://github.com/sj-tech-sweden/stockwire-rental/issues/782)) ([fe940d3](https://github.com/sj-tech-sweden/stockwire-rental/commit/fe940d3fdb0afa6d1ce1422b57832a5388c259f5))

## [0.28.0](https://github.com/sj-tech-sweden/stockwire-rental/compare/0.27.0...0.28.0) (2026-11-14)


### Features

* **deps:** update dependency openai to &gt;=3.51.0,&lt;3.52.0 ([#779](https://github.com/sj-tech-sweden/stockwire-rental/issues/779)) ([72f4a94](https://github.com/sj-tech-sweden/stockwire-rental/commit/72f4a944015dbe99b2fdf6985755635a65f17cc1))
* **deps:** update dependency pypdf to &gt;=7,&lt;7.2 ([#771](https://github.com/sj-tech-sweden/stockwire-rental/issues/771)) ([627061e](https://github.com/sj-tech-sweden/stockwire-rental/commit/627061ed022926738dc84993fec0bb10ca502c12))
* **inventory:** clone a product as a starting point ([#774](https://github.com/sj-tech-sweden/stockwire-rental/issues/774)) ([00658cc](https://github.com/sj-tech-sweden/stockwire-rental/commit/00658cc9c794d468bd89b127c8d401a766facf67))
* **jobs:** allow inline venue creation when creating a job ([#781](https://github.com/sj-tech-sweden/stockwire-rental/issues/781)) ([1e70f08](https://github.com/sj-tech-sweden/stockwire-rental/commit/1e70f082ebf1f67915c4d3f4bd6472d026a51db2))


### Bug Fixes

* **deps:** update dependency boto3 to v1.44.3 ([#777](https://github.com/sj-tech-sweden/stockwire-rental/issues/777)) ([fa0d141](https://github.com/sj-tech-sweden/stockwire-rental/commit/fa0d1414dd399cd28d7f8f2e9447d21061eaf089))
* **deps:** update dependency fastapi to v0.162.6 ([#773](https://github.com/sj-tech-sweden/stockwire-rental/issues/773)) ([402330e](https://github.com/sj-tech-sweden/stockwire-rental/commit/402330eff2f97400392295a3cedcac2dcef99ef3))
* **deps:** update dependency fastapi to v0.162.7 ([#775](https://github.com/sj-tech-sweden/stockwire-rental/issues/775)) ([3cb6bb8](https://github.com/sj-tech-sweden/stockwire-rental/commit/3cb6bb8134121ab1a400293b502015eaadc64afc))
* **deps:** update dependency pydantic-settings to v2.16.3 ([#770](https://github.com/sj-tech-sweden/stockwire-rental/issues/770)) ([c238b08](https://github.com/sj-tech-sweden/stockwire-rental/commit/c238b081f83b53349b416f944772cb67fb8267b8))
* **deps:** update dependency vue-router to v5.5.1 ([#776](https://github.com/sj-tech-sweden/stockwire-rental/issues/776)) ([140106f](https://github.com/sj-tech-sweden/stockwire-rental/commit/140106f7a212d938dd9921c444aaadc87da3a081))
* **deps:** update frontend dependencies ([#778](https://github.com/sj-tech-sweden/stockwire-rental/issues/778)) ([a419fa3](https://github.com/sj-tech-sweden/stockwire-rental/commit/a419fa325f76fb68e75903766b1691357326de65))

## [0.27.0](https://github.com/sj-tech-sweden/stockwire-rental/compare/0.26.0...0.27.0) (2026-11-13)


### ⚠ BREAKING CHANGES

* **deps:** Update dependency pypdf to v7 ([#746](https://github.com/sj-tech-sweden/stockwire-rental/issues/746))
* **deps:** Update dependency jsdom to v31 ([#742](https://github.com/sj-tech-sweden/stockwire-rental/issues/742))

### Features

* **deps:** update dependency boto3 to v1.44.0 ([#755](https://github.com/sj-tech-sweden/stockwire-rental/issues/755)) ([9a560dd](https://github.com/sj-tech-sweden/stockwire-rental/commit/9a560ddf259a60f4ca0ecbf9f014ef34c61e18ad))
* **deps:** Update dependency jsdom to v31 ([#742](https://github.com/sj-tech-sweden/stockwire-rental/issues/742)) ([874be04](https://github.com/sj-tech-sweden/stockwire-rental/commit/874be045199c46be26cb0729ae82c5acc343682c))
* **deps:** update dependency openai to &gt;=3.44.0,&lt;3.45.0 ([#733](https://github.com/sj-tech-sweden/stockwire-rental/issues/733)) ([57c2f83](https://github.com/sj-tech-sweden/stockwire-rental/commit/57c2f83f2ffd6475ecd08869deea7f6655220d95))
* **deps:** update dependency openai to &gt;=3.45.0,&lt;3.46.0 ([#736](https://github.com/sj-tech-sweden/stockwire-rental/issues/736)) ([0344586](https://github.com/sj-tech-sweden/stockwire-rental/commit/0344586ad99d1721f0a38fc7ee47ce49fc6a982d))
* **deps:** update dependency openai to &gt;=3.46.0,&lt;3.47.0 ([#740](https://github.com/sj-tech-sweden/stockwire-rental/issues/740)) ([24b70ab](https://github.com/sj-tech-sweden/stockwire-rental/commit/24b70ab364b389f21cb5b61012085ac1991a35af))
* **deps:** update dependency openai to &gt;=3.49.0,&lt;3.50.0 ([#752](https://github.com/sj-tech-sweden/stockwire-rental/issues/752)) ([e3ffd1a](https://github.com/sj-tech-sweden/stockwire-rental/commit/e3ffd1a0e9127a466e4554b9ed3b91f6d7f75ffa))
* **deps:** update dependency openai to &gt;=3.50.0,&lt;3.51.0 ([#765](https://github.com/sj-tech-sweden/stockwire-rental/issues/765)) ([dce4050](https://github.com/sj-tech-sweden/stockwire-rental/commit/dce4050b3e78f1600c820a742b210c82a60de3da))
* **deps:** update dependency paho-mqtt to v2.2.0 ([#739](https://github.com/sj-tech-sweden/stockwire-rental/issues/739)) ([5e8f24a](https://github.com/sj-tech-sweden/stockwire-rental/commit/5e8f24a4dfb82aba26ae6e6d377016edc7e14b58))
* **deps:** Update dependency pypdf to v7 ([#746](https://github.com/sj-tech-sweden/stockwire-rental/issues/746)) ([1680312](https://github.com/sj-tech-sweden/stockwire-rental/commit/1680312af63b63ee24aef31852396610a1582dd4))
* **deps:** update dependency pytest-asyncio to v1.5.0 ([#766](https://github.com/sj-tech-sweden/stockwire-rental/issues/766)) ([3432e62](https://github.com/sj-tech-sweden/stockwire-rental/commit/3432e62743566b9710676341b14c4bf5c2acc894))
* **deps:** update dependency python to 3.15 ([#631](https://github.com/sj-tech-sweden/stockwire-rental/issues/631)) ([941d021](https://github.com/sj-tech-sweden/stockwire-rental/commit/941d0218343e16626d8f4f928e2a3c39e1f7ae72))
* **deps:** update dependency vue-router to v5.5.0 ([#756](https://github.com/sj-tech-sweden/stockwire-rental/issues/756)) ([00b845b](https://github.com/sj-tech-sweden/stockwire-rental/commit/00b845bcac2935b075d5d5b4f8491c2b9ba89589))
* **deps:** update docker image updates ([#636](https://github.com/sj-tech-sweden/stockwire-rental/issues/636)) ([4a2b5db](https://github.com/sj-tech-sweden/stockwire-rental/commit/4a2b5db76f99bc54cbe8bace4670bfe2deaab825))
* **deps:** update frontend dependencies to v1.65.0 ([#745](https://github.com/sj-tech-sweden/stockwire-rental/issues/745)) ([a7ec8c0](https://github.com/sj-tech-sweden/stockwire-rental/commit/a7ec8c0d230fd618247b31c7f2524ddad865edf8))
* **inventory:** model digital-console mixer bus pools in product specs ([#769](https://github.com/sj-tech-sweden/stockwire-rental/issues/769)) ([ef0847b](https://github.com/sj-tech-sweden/stockwire-rental/commit/ef0847b6e42d5baea5cd7252dcbfb875144c480e))


### Bug Fixes

* **auth:** verify OIDC id_token against parsed JWK key ([#767](https://github.com/sj-tech-sweden/stockwire-rental/issues/767)) ([bad624b](https://github.com/sj-tech-sweden/stockwire-rental/commit/bad624bbde941a81668db1a1dad43cb98224de91))
* **deps:** update dependency boto3 to v1.43.124 ([#738](https://github.com/sj-tech-sweden/stockwire-rental/issues/738)) ([b8c1d8e](https://github.com/sj-tech-sweden/stockwire-rental/commit/b8c1d8ef055abb2032c5676d585268ab91c28586))
* **deps:** update dependency boto3 to v1.43.125 ([#743](https://github.com/sj-tech-sweden/stockwire-rental/issues/743)) ([1ee2faa](https://github.com/sj-tech-sweden/stockwire-rental/commit/1ee2faa0c0a09f925e791cc3effe983b9579f933))
* **deps:** update dependency boto3 to v1.43.126 ([#747](https://github.com/sj-tech-sweden/stockwire-rental/issues/747)) ([a6b9983](https://github.com/sj-tech-sweden/stockwire-rental/commit/a6b998395e732171f9397d2666839ca69d1032c7))
* **deps:** update dependency boto3 to v1.43.127 ([#750](https://github.com/sj-tech-sweden/stockwire-rental/issues/750)) ([49e43ba](https://github.com/sj-tech-sweden/stockwire-rental/commit/49e43bacf8d3f451c0864199c5287b5c1c63ec97))
* **deps:** update dependency boto3 to v1.44.1 ([#757](https://github.com/sj-tech-sweden/stockwire-rental/issues/757)) ([5d37be8](https://github.com/sj-tech-sweden/stockwire-rental/commit/5d37be8c9937429188fbb047733cbba09c386ff3))
* **deps:** update dependency boto3 to v1.44.2 ([#763](https://github.com/sj-tech-sweden/stockwire-rental/issues/763)) ([f7d18f6](https://github.com/sj-tech-sweden/stockwire-rental/commit/f7d18f6df9a01881f519c0d2bf18dc3a64a055ad))
* **deps:** update dependency fake-indexeddb to v6.2.8 ([#749](https://github.com/sj-tech-sweden/stockwire-rental/issues/749)) ([065d637](https://github.com/sj-tech-sweden/stockwire-rental/commit/065d63796f542e988432f5e308cd002b5a48d230))
* **deps:** update dependency fastapi to v0.162.2 ([#748](https://github.com/sj-tech-sweden/stockwire-rental/issues/748)) ([e8a77ac](https://github.com/sj-tech-sweden/stockwire-rental/commit/e8a77ac8f40f189ad0c02e27982f1471d0dc8d0c))
* **deps:** update dependency fastapi to v0.162.4 ([#753](https://github.com/sj-tech-sweden/stockwire-rental/issues/753)) ([c5413cd](https://github.com/sj-tech-sweden/stockwire-rental/commit/c5413cd3145c11fe2a81141d0812900f236e58de))
* **deps:** update dependency fastapi to v0.162.5 ([#758](https://github.com/sj-tech-sweden/stockwire-rental/issues/758)) ([72c1b52](https://github.com/sj-tech-sweden/stockwire-rental/commit/72c1b52eb20b5a5bdf640002a936378813a09ced))
* **deps:** update dependency jsdom to v31.0.1 ([#768](https://github.com/sj-tech-sweden/stockwire-rental/issues/768)) ([eb5bc67](https://github.com/sj-tech-sweden/stockwire-rental/commit/eb5bc67007f33bfe1861c2b700298af6b37a38be))
* **deps:** update dependency psycopg to v3.3.8 ([#737](https://github.com/sj-tech-sweden/stockwire-rental/issues/737)) ([fb1543c](https://github.com/sj-tech-sweden/stockwire-rental/commit/fb1543cdda0ff636d1114336ab126275c2c83b79))
* **deps:** update dependency psycopg to v3.3.9 ([#761](https://github.com/sj-tech-sweden/stockwire-rental/issues/761)) ([e24160c](https://github.com/sj-tech-sweden/stockwire-rental/commit/e24160cc1a4e800a40f4dbd824911862751c84d3))
* **deps:** update dependency ruff to v0.17.4 ([#744](https://github.com/sj-tech-sweden/stockwire-rental/issues/744)) ([b71f582](https://github.com/sj-tech-sweden/stockwire-rental/commit/b71f58222bcfba500f7f13399c80e9f068e35c13))
* **deps:** update dependency ruff to v0.17.5 ([#762](https://github.com/sj-tech-sweden/stockwire-rental/issues/762)) ([fc812eb](https://github.com/sj-tech-sweden/stockwire-rental/commit/fc812eb6745926ecd470aa1ef284b16bf30bc809))
* **deps:** update dependency sqlalchemy to v2.1.7 ([#732](https://github.com/sj-tech-sweden/stockwire-rental/issues/732)) ([62db65c](https://github.com/sj-tech-sweden/stockwire-rental/commit/62db65cb416f3a35c6eff180b36bcf3da49318bd))
* **deps:** update dependency sqlalchemy to v2.1.8 ([#735](https://github.com/sj-tech-sweden/stockwire-rental/issues/735)) ([6b480da](https://github.com/sj-tech-sweden/stockwire-rental/commit/6b480daaa4355d2de8a44f7f30339d92b152bccf))
* **deps:** update dependency vue to v3.5.45 ([#741](https://github.com/sj-tech-sweden/stockwire-rental/issues/741)) ([12715cb](https://github.com/sj-tech-sweden/stockwire-rental/commit/12715cbed7941801a2bcfc890f2eecb2d6ba7fc7))
* **deps:** update frontend dependencies ([#751](https://github.com/sj-tech-sweden/stockwire-rental/issues/751)) ([da479f2](https://github.com/sj-tech-sweden/stockwire-rental/commit/da479f29805ee1554457fec2fbdff2f2b6fbdb1a))
* **deps:** update frontend dependencies ([#764](https://github.com/sj-tech-sweden/stockwire-rental/issues/764)) ([9c88131](https://github.com/sj-tech-sweden/stockwire-rental/commit/9c8813118f55ace2e51cb3c9548347177886f68e))
* **deps:** update grafana/grafana docker tag to v13.3.1 ([#754](https://github.com/sj-tech-sweden/stockwire-rental/issues/754)) ([b2aa5cf](https://github.com/sj-tech-sweden/stockwire-rental/commit/b2aa5cfd54a196a67dbf1fee9dde98bbf41f001d))

## [0.26.0](https://github.com/sj-tech-sweden/stockwire-rental/compare/0.25.0...0.26.0) (2026-11-03)


### Features

* **assistant:** add rental operations tools ([f672b44](https://github.com/sj-tech-sweden/stockwire-rental/commit/f672b44248eb6f69e02ee96c7deed582e3861e86))
* **deps:** update dependency openai to &gt;=3.41.0,&lt;3.42.0 ([d56357d](https://github.com/sj-tech-sweden/stockwire-rental/commit/d56357db6578c0f287ff23eaf6d8a9c2c755db2a))
* **deps:** update dependency openai to &gt;=3.41.0,&lt;3.42.0 ([cbfdeba](https://github.com/sj-tech-sweden/stockwire-rental/commit/cbfdebaf89622ae24f6e73b34ce89ca717692407))
* **deps:** update dependency openai to &gt;=3.42.0,&lt;3.43.0 ([29aa09d](https://github.com/sj-tech-sweden/stockwire-rental/commit/29aa09d66410cede6cb26a213a484ec8e1394f05))
* **deps:** update dependency openai to &gt;=3.42.0,&lt;3.43.0 ([607f9d8](https://github.com/sj-tech-sweden/stockwire-rental/commit/607f9d8f3f55e15d604fb60d4332fcfd52059e98))
* **deps:** update dependency vitest to v5.1.0 ([03a2072](https://github.com/sj-tech-sweden/stockwire-rental/commit/03a207213246893ed1233788dc7cc4097e9827b9))
* **deps:** update dependency vitest to v5.1.0 ([e94f60a](https://github.com/sj-tech-sweden/stockwire-rental/commit/e94f60a749f70a2b227a576492fc2568fc469b6d))
* **inventory:** add batch availability product listings ([40f2dd0](https://github.com/sj-tech-sweden/stockwire-rental/commit/40f2dd092892193cb0f46797cafaf18f18104956))
* **inventory:** add product availability and connector specs ([8011dfd](https://github.com/sj-tech-sweden/stockwire-rental/commit/8011dfdc11e799a76b174bca8467b9ef4001158b))
* **mcp:** add OAuth-protected MCP server and bridge SSO into login ([5aa0541](https://github.com/sj-tech-sweden/stockwire-rental/commit/5aa0541f2b367909ff986dc45b3fba013a68f652))
* **mcp:** OAuth-protected MCP server with SSO bridge ([8df5b0d](https://github.com/sj-tech-sweden/stockwire-rental/commit/8df5b0dea7dfbbbd81735ee2da9158dfddd49f21))


### Bug Fixes

* **deps:** update dependency boto3 to v1.43.121 ([3f30866](https://github.com/sj-tech-sweden/stockwire-rental/commit/3f308665abd0f1c4b219c4a039e35305ae7b3f89))
* **deps:** update dependency boto3 to v1.43.121 ([31b5d36](https://github.com/sj-tech-sweden/stockwire-rental/commit/31b5d36d609b74ce30bf4a63d1f0cbff105cb569))
* **deps:** update dependency boto3 to v1.43.122 ([e406d5d](https://github.com/sj-tech-sweden/stockwire-rental/commit/e406d5df6b05fd7bd6634547b0f6071b9bb547d0))
* **deps:** update dependency boto3 to v1.43.122 ([9a2a4cf](https://github.com/sj-tech-sweden/stockwire-rental/commit/9a2a4cff25612163ea775938ccf4934f6aa0aa1c))
* **deps:** update dependency boto3 to v1.43.123 ([8313e3a](https://github.com/sj-tech-sweden/stockwire-rental/commit/8313e3a999bffeba7c4154ee8db6bde0bc02da96))
* **deps:** update dependency boto3 to v1.43.123 ([c170cff](https://github.com/sj-tech-sweden/stockwire-rental/commit/c170cff3a9432efd1eab6ae599f4949bfb572b59))
* **deps:** update dependency fake-indexeddb to v6.2.7 ([645f0b4](https://github.com/sj-tech-sweden/stockwire-rental/commit/645f0b44a9d8f0071bb81fa08af596c4d70d6d15))
* **deps:** update dependency fake-indexeddb to v6.2.7 ([5c61c2c](https://github.com/sj-tech-sweden/stockwire-rental/commit/5c61c2c0b7944fe0bce01f71743dc975c824810d))
* **deps:** update dependency psycopg to v3.3.7 ([ab94e6a](https://github.com/sj-tech-sweden/stockwire-rental/commit/ab94e6ab55d16fce19debd19e27ac3de46239b0c))
* **deps:** update dependency psycopg to v3.3.7 ([9b09796](https://github.com/sj-tech-sweden/stockwire-rental/commit/9b09796fcfd0d44bc1a71708c1b0bb9b1b0c48ec))
* **deps:** update dependency pydantic-settings to v2.16.2 ([98d9fa6](https://github.com/sj-tech-sweden/stockwire-rental/commit/98d9fa607c160c4964d858f9734c59aa68f77e8c))
* **deps:** update dependency pydantic-settings to v2.16.2 ([6a22939](https://github.com/sj-tech-sweden/stockwire-rental/commit/6a22939ba8e0a9756093d554f7c5791aceb9577e))
* **deps:** update dependency pytest-asyncio to v1.4.1.post1 ([1a96e9c](https://github.com/sj-tech-sweden/stockwire-rental/commit/1a96e9ce9e3b61eec13f20a2d2cd850d8abf66c2))
* **deps:** update dependency pytest-asyncio to v1.4.1.post1 ([031cc96](https://github.com/sj-tech-sweden/stockwire-rental/commit/031cc9613d9e98e7628089d3aeba2a0730f604b6))
* **deps:** update dependency python-multipart to v0.0.33 ([b4513b3](https://github.com/sj-tech-sweden/stockwire-rental/commit/b4513b35b4b1b601c7b24a1ba0d0f9604eef0247))
* **deps:** update dependency python-multipart to v0.0.33 ([ff3305e](https://github.com/sj-tech-sweden/stockwire-rental/commit/ff3305e5b3164c08d7210474edd4a3115bef03ef))
* **deps:** update dependency vue-i18n to v11.4.17 ([3306aa0](https://github.com/sj-tech-sweden/stockwire-rental/commit/3306aa000680abb3579b7cfd9f26238a0c66f41c))
* **deps:** update dependency vue-i18n to v11.4.17 ([bbda340](https://github.com/sj-tech-sweden/stockwire-rental/commit/bbda34074538e82b046a51029d097ed4253c31b4))
* **deps:** update dependency vue-i18n to v11.4.18 ([3aabc93](https://github.com/sj-tech-sweden/stockwire-rental/commit/3aabc93269e6583e38272592391c613dc2a07570))
* **deps:** update dependency vue-i18n to v11.4.18 ([52397b6](https://github.com/sj-tech-sweden/stockwire-rental/commit/52397b6c4c44564750966947a55662937fe6f0af))
* **inventory:** remove unused connector kinds constant ([2f42234](https://github.com/sj-tech-sweden/stockwire-rental/commit/2f42234e9fd01d4c33bb9a81b4f8ba0eb0751715))


### Miscellaneous

* **deps:** bump follow-redirects ([d9f45d5](https://github.com/sj-tech-sweden/stockwire-rental/commit/d9f45d555b8bb4573056c6056c3b114c543fa29c))
* **deps:** bump follow-redirects from 1.16.1 to 1.16.2 in /frontend in the npm_and_yarn group across 1 directory ([b0a1b86](https://github.com/sj-tech-sweden/stockwire-rental/commit/b0a1b86b7c492bfe9b3f56bccfed6c7b0c76e4e2))

## [0.25.0](https://github.com/sj-tech-sweden/stockwire-rental/compare/0.24.0...0.25.0) (2026-10-28)


### ⚠ BREAKING CHANGES

* **deps:** Update Node.js to v26
* **deps:** Update dependency node to v26

### Features

* **deps:** update dependency axios to v1.21.0 ([adb3731](https://github.com/sj-tech-sweden/stockwire-rental/commit/adb37317249379446840dcb97c02556c4d65c334))
* **deps:** update dependency axios to v1.21.0 ([43e87d4](https://github.com/sj-tech-sweden/stockwire-rental/commit/43e87d498cfbc2de2bd6424d32f950e4ae6bbce1))
* **deps:** Update dependency node to v26 ([af53efb](https://github.com/sj-tech-sweden/stockwire-rental/commit/af53efbdde407c396d82fa923bfaca56e70f9b4a))
* **deps:** update dependency openai to &gt;=3.39.0,&lt;3.40.0 ([a916e46](https://github.com/sj-tech-sweden/stockwire-rental/commit/a916e4645204314c3f7e41409f47f6843b6b203c))
* **deps:** update dependency openai to &gt;=3.39.0,&lt;3.40.0 ([d7d0f61](https://github.com/sj-tech-sweden/stockwire-rental/commit/d7d0f617b0bdde26a2abb0d3a637524ef4159780))
* **deps:** update dependency openai to &gt;=3.40.0,&lt;3.41.0 ([2814b31](https://github.com/sj-tech-sweden/stockwire-rental/commit/2814b31b8d741151f7283823d24ef660891210a1))
* **deps:** update dependency openai to &gt;=3.40.0,&lt;3.41.0 ([3c8e5c3](https://github.com/sj-tech-sweden/stockwire-rental/commit/3c8e5c3f48b59b1d6faf9d0acaed01b35ed26679))
* **deps:** update dependency pytest to v9.2.0 ([c556253](https://github.com/sj-tech-sweden/stockwire-rental/commit/c55625353b9688a28c184b978f5c6d0211422ded))
* **deps:** update dependency pytest to v9.2.0 ([3ee0b98](https://github.com/sj-tech-sweden/stockwire-rental/commit/3ee0b98c2b230e0fa50862629eaf52692242d28b))
* **deps:** Update Node.js to v26 ([6eb5924](https://github.com/sj-tech-sweden/stockwire-rental/commit/6eb5924228dc171d51f9edd8b16ffdb83027ff28))
* **inventory:** add fixture profile specifications ([e7213b9](https://github.com/sj-tech-sweden/stockwire-rental/commit/e7213b9c14e1e74aa117faf18fd8f77677b470b7))
* **inventory:** add projector throw and lens specs ([f179c11](https://github.com/sj-tech-sweden/stockwire-rental/commit/f179c11d2cfa6e56c77f5e91190a1e4d563e3941))


### Bug Fixes

* **deps:** update dependency boto3 to v1.43.119 ([9b78f7f](https://github.com/sj-tech-sweden/stockwire-rental/commit/9b78f7f91899087f9b1c75e20043ccdc2b632f54))
* **deps:** update dependency boto3 to v1.43.119 ([582c422](https://github.com/sj-tech-sweden/stockwire-rental/commit/582c4226f773fdadff10dfac4fc0d221e3a512d4))
* **deps:** update dependency boto3 to v1.43.120 ([60e8d97](https://github.com/sj-tech-sweden/stockwire-rental/commit/60e8d97cf5ecc5546fb4f3156efb755755008c0f))
* **deps:** update dependency boto3 to v1.43.120 ([d191b2c](https://github.com/sj-tech-sweden/stockwire-rental/commit/d191b2c63693730b79aeadb6df83a4ac23350e77))
* **deps:** update dependency ruff to v0.17.3 ([11cf0c6](https://github.com/sj-tech-sweden/stockwire-rental/commit/11cf0c6b0750ed15bf7e64fa8120c7454d111b3f))
* **deps:** update dependency ruff to v0.17.3 ([d21cb6d](https://github.com/sj-tech-sweden/stockwire-rental/commit/d21cb6d78168c1138f0cb2ffb3f2f15d1eb650e7))


### Miscellaneous

* **release:** keep pre-1.0 breaking bumps minor ([9946f56](https://github.com/sj-tech-sweden/stockwire-rental/commit/9946f569518d87a802e4d715492f2eeaba0d71fa))

## [0.24.0](https://github.com/sj-tech-sweden/stockwire-rental/compare/0.23.0...0.24.0) (2026-10-26)


### Features

* **inventory:** add video and camera specs ([122d3d6](https://github.com/sj-tech-sweden/stockwire-rental/commit/122d3d63ac11090c26ed4e244474284171c03434))
* **inventory:** calculate camera sensor width ([f2974f6](https://github.com/sj-tech-sweden/stockwire-rental/commit/f2974f637b975edee62e5f5105c861b43fc35163))


### Bug Fixes

* **inventory:** preserve and display product specs ([08d45ad](https://github.com/sj-tech-sweden/stockwire-rental/commit/08d45ad93122caab57424da3463eafdd40126d31))

## [0.23.0](https://github.com/sj-tech-sweden/stockwire-rental/compare/0.22.0...0.23.0) (2026-10-26)


### Features

* **inventory:** allow manual speaker throw length ([23e0e1e](https://github.com/sj-tech-sweden/stockwire-rental/commit/23e0e1e536785128765607f3180b4621f36a8ef7))

## [0.22.0](https://github.com/sj-tech-sweden/stockwire-rental/compare/0.21.0...0.22.0) (2026-10-26)


### Features

* **deps:** update dependency fastapi to v0.162.0 ([74b8dda](https://github.com/sj-tech-sweden/stockwire-rental/commit/74b8ddad2029119e3765683fc4b7c8936fef4399))
* **deps:** update dependency fastapi to v0.162.0 ([a1da092](https://github.com/sj-tech-sweden/stockwire-rental/commit/a1da09266484147eb7a8c544a5baab6a732e5998))
* **inventory:** add calculated speaker throw specs ([f5cc083](https://github.com/sj-tech-sweden/stockwire-rental/commit/f5cc0838a28594f2632510f3278eff1d9e64a1c1))
* **inventory:** add calculated speaker throw specs ([02d6b13](https://github.com/sj-tech-sweden/stockwire-rental/commit/02d6b1300079e17e753feda63043d72774c87807))


### Bug Fixes

* **deps:** update dependency pytest-asyncio to v1.4.1 ([42bd5d6](https://github.com/sj-tech-sweden/stockwire-rental/commit/42bd5d637d8c250f8c3c6c81baadcd054ca62d43))
* **deps:** update dependency pytest-asyncio to v1.4.1 ([7d30dcd](https://github.com/sj-tech-sweden/stockwire-rental/commit/7d30dcdd87b24da6b74ec477ea4a79765ec38353))


### Miscellaneous

* **deps:** bump the npm_and_yarn group across 2 directories with 4 updates ([018af21](https://github.com/sj-tech-sweden/stockwire-rental/commit/018af210bf792aea8722f40eb4f4f4455b478d1c))
* **deps:** bump the npm_and_yarn group across 2 directories with 4 updates ([43cff28](https://github.com/sj-tech-sweden/stockwire-rental/commit/43cff2881665440731e332b9e218d3fd9c4a25d1))

## [0.21.0](https://github.com/sj-tech-sweden/stockwire-rental/compare/0.20.0...0.21.0) (2026-10-23)


### Features

* **settings:** add opt-in flag to relax SSRF check for integration connection tests ([ec0cfcf](https://github.com/sj-tech-sweden/stockwire-rental/commit/ec0cfcffdec43068ea064b6834e93020f0ace4e9))
* **settings:** add opt-in flag to relax SSRF check for integration connection tests ([318dd0d](https://github.com/sj-tech-sweden/stockwire-rental/commit/318dd0dd88c26a9520343120d62cb787e5817c51))

## [0.20.0](https://github.com/sj-tech-sweden/stockwire-rental/compare/0.19.2...0.20.0) (2026-10-23)


### Features

* add quotes generator and pluggable vendor catalog import ([904de9c](https://github.com/sj-tech-sweden/stockwire-rental/commit/904de9c758ceecfde0f9c2b27ce46c08c562a407))
* **deps:** update dependency fastapi to v0.144.0 ([e51852a](https://github.com/sj-tech-sweden/stockwire-rental/commit/e51852a1fa3bf1cffa6b917613c21c7156ffeebe))
* **deps:** update dependency fastapi to v0.144.0 ([93d831b](https://github.com/sj-tech-sweden/stockwire-rental/commit/93d831b0b7c83ca3d40a6a373b32ff0afee3d04e))
* **deps:** update dependency fastapi to v0.146.0 ([14479ea](https://github.com/sj-tech-sweden/stockwire-rental/commit/14479ea14f0fedff0a249a149f6528fa8e144496))
* **deps:** update dependency fastapi to v0.146.0 ([a051c65](https://github.com/sj-tech-sweden/stockwire-rental/commit/a051c652b9da01d59f9357b27920cf9bf0269a5c))
* **deps:** update dependency fastapi to v0.147.0 ([82d8d0f](https://github.com/sj-tech-sweden/stockwire-rental/commit/82d8d0f1678dd8d65583a8517fcdc97040b41cd4))
* **deps:** update dependency fastapi to v0.147.0 ([5462069](https://github.com/sj-tech-sweden/stockwire-rental/commit/54620695b3cef30ac5df52eabbf31845284301f7))
* **deps:** update dependency fastapi to v0.151.0 ([1c9db20](https://github.com/sj-tech-sweden/stockwire-rental/commit/1c9db20ece3a38ce5ef1eb7a8d415f4db7a0e2ac))
* **deps:** update dependency fastapi to v0.151.0 ([cbd654d](https://github.com/sj-tech-sweden/stockwire-rental/commit/cbd654d1f1b36c50fcad3249c57c4c144666c5e6))
* **deps:** update dependency fastapi to v0.156.4 ([b330492](https://github.com/sj-tech-sweden/stockwire-rental/commit/b330492a41f98f052f16e45173305baf02f8123a))
* **deps:** update dependency fastapi to v0.156.4 ([ee56115](https://github.com/sj-tech-sweden/stockwire-rental/commit/ee56115cd7dfc746a9cec5ae4cf41a0e8cbf2d85))
* **deps:** update dependency fastapi to v0.159.1 ([4fffee8](https://github.com/sj-tech-sweden/stockwire-rental/commit/4fffee8e63b548b78a0e2fe13d10079b01741cce))
* **deps:** update dependency fastapi to v0.159.1 ([1f4e1aa](https://github.com/sj-tech-sweden/stockwire-rental/commit/1f4e1aa3637f29297353681e0ab7aa535a5f4c91))
* **deps:** update dependency fastapi to v0.161.1 ([5d2113a](https://github.com/sj-tech-sweden/stockwire-rental/commit/5d2113a2ce481e68e6164a56c26a7e9ac13272e2))
* **deps:** update dependency fastapi to v0.161.1 ([a25bf86](https://github.com/sj-tech-sweden/stockwire-rental/commit/a25bf863c1afb8ca9c0c53b305f020370baac816))
* **deps:** update dependency openai to &gt;=3.31.0,&lt;3.32.0 ([6630dab](https://github.com/sj-tech-sweden/stockwire-rental/commit/6630dabeaba11a0313ab33ce7bd39f3248f93cf9))
* **deps:** update dependency openai to &gt;=3.31.0,&lt;3.32.0 ([e6c565d](https://github.com/sj-tech-sweden/stockwire-rental/commit/e6c565d9c2f5c03183921603f1f046ca12782a3c))
* **deps:** update dependency openai to &gt;=3.33.0,&lt;3.34.0 ([fb1462a](https://github.com/sj-tech-sweden/stockwire-rental/commit/fb1462af94f7a8d2ff9b409d78b8d24d49f1ecfe))
* **deps:** update dependency openai to &gt;=3.33.0,&lt;3.34.0 ([23db1cc](https://github.com/sj-tech-sweden/stockwire-rental/commit/23db1ccc413ddfcb53e050020f5a7f1dbeb6b5b6))
* **deps:** update dependency openai to &gt;=3.34.0,&lt;3.35.0 ([43f6c11](https://github.com/sj-tech-sweden/stockwire-rental/commit/43f6c1152f6b05894961e528e34aeb8bb732477b))
* **deps:** update dependency openai to &gt;=3.34.0,&lt;3.35.0 ([190318f](https://github.com/sj-tech-sweden/stockwire-rental/commit/190318fdc818eb06fc80cf040715b0a658288628))
* **deps:** update dependency openai to &gt;=3.35.0,&lt;3.36.0 ([16aa4f7](https://github.com/sj-tech-sweden/stockwire-rental/commit/16aa4f7642002082214e8ac379d1a7c0970cfb95))
* **deps:** update dependency openai to &gt;=3.35.0,&lt;3.36.0 ([5051c7b](https://github.com/sj-tech-sweden/stockwire-rental/commit/5051c7b83ed86c8c09416f46e6197f19dd30cf64))
* **deps:** update dependency openai to &gt;=3.36.1,&lt;3.37.0 ([28c3855](https://github.com/sj-tech-sweden/stockwire-rental/commit/28c3855751d5b8b27c50ddcf2e0288b7b986663f))
* **deps:** update dependency openai to &gt;=3.36.1,&lt;3.37.0 ([cd343b6](https://github.com/sj-tech-sweden/stockwire-rental/commit/cd343b649d33d6a9c9ddd628064ef1b62a8a0b15))
* **deps:** update dependency openai to &gt;=3.37.0,&lt;3.38.0 ([7ad4093](https://github.com/sj-tech-sweden/stockwire-rental/commit/7ad40931f547a788a4b68642e35605a4f418359e))
* **deps:** update dependency openai to &gt;=3.37.0,&lt;3.38.0 ([fb42d06](https://github.com/sj-tech-sweden/stockwire-rental/commit/fb42d0630b81c68092875e935e678eab7b719a91))
* **deps:** update dependency pydantic-settings to v2.16.0 ([40001d4](https://github.com/sj-tech-sweden/stockwire-rental/commit/40001d4df3741a8e25d6eb1d0abc61b0cf2068e3))
* **deps:** update dependency pydantic-settings to v2.16.0 ([1ac725e](https://github.com/sj-tech-sweden/stockwire-rental/commit/1ac725e32c7fd39b7a184946cb4e79196318fe31))
* **deps:** update dependency pypdf to &gt;=6.21,&lt;6.22 ([fde45b0](https://github.com/sj-tech-sweden/stockwire-rental/commit/fde45b0f4d27f63196fd1528a8f0654e30113965))
* **deps:** update dependency pypdf to &gt;=6.21,&lt;6.22 ([f16d478](https://github.com/sj-tech-sweden/stockwire-rental/commit/f16d4781d9ab08bbd6635c7ea82b301698e0ee92))
* **deps:** update dependency reportlab to &gt;=5,&lt;5.2 ([591e0eb](https://github.com/sj-tech-sweden/stockwire-rental/commit/591e0ebc734d5ae1eb21c1d3c5aac667473b88fd))
* **deps:** update dependency reportlab to &gt;=5,&lt;5.2 ([9dc38f5](https://github.com/sj-tech-sweden/stockwire-rental/commit/9dc38f5acd7d6315eeb42ad0dcfd6a596787d00c))
* **deps:** update frontend dependencies ([d2ba978](https://github.com/sj-tech-sweden/stockwire-rental/commit/d2ba9784936beb9d930f07552652db4fb58733fa))
* **deps:** update frontend dependencies ([329c848](https://github.com/sj-tech-sweden/stockwire-rental/commit/329c848eaf1b7cef14fcd116123f19627f2cb455))
* **integrations:** add Stagewire integration, grouped product specs, and cable custom-field migration ([a224833](https://github.com/sj-tech-sweden/stockwire-rental/commit/a2248336f17b06824146d23c676584fcd78a2960))
* **integrations:** Stagewire integration, grouped product specs, cable custom-field migration ([f86bfa4](https://github.com/sj-tech-sweden/stockwire-rental/commit/f86bfa451fdfeea8f3f5f6c318e0245b10203767))
* **labels:** add brother thermal label printing ([2794f2a](https://github.com/sj-tech-sweden/stockwire-rental/commit/2794f2a12483cf225b7b991e5e275ac9d0eb0096))
* **labels:** add brother thermal label printing ([a0de57c](https://github.com/sj-tech-sweden/stockwire-rental/commit/a0de57ce287d44bf1e2ebcf6f90732308466cee8))
* purchasing workflow, vendor catalog import and quotes ([0ec399e](https://github.com/sj-tech-sweden/stockwire-rental/commit/0ec399e8cafa7fe20c8838715924bb15839626b6))
* purchasing workflow, vendor catalog import and quotes ([677bd08](https://github.com/sj-tech-sweden/stockwire-rental/commit/677bd08f53f3767aebcaeb680ae2b9b5ef03b064))


### Bug Fixes

* address code-quality findings and alembic downgrade failure ([d97edc7](https://github.com/sj-tech-sweden/stockwire-rental/commit/d97edc7d36f48bbf0139adf78b5a8be1489480fb))
* **alembic:** add missing email and phone columns to companies table ([1775e2c](https://github.com/sj-tech-sweden/stockwire-rental/commit/1775e2c8797af1348e94828c131dd4525ebfa8d1))
* **alembic:** resolve duplicate 0104 revision by renumbering remove-legacy-customer to 0105 ([5ae23b3](https://github.com/sj-tech-sweden/stockwire-rental/commit/5ae23b3d97da3b13925dc55ced680a478887bed9))
* **auth:** import PyJWTError (JWTError alias removed in PyJWT 2.x) ([9b72eb3](https://github.com/sj-tech-sweden/stockwire-rental/commit/9b72eb367ccb0607dd8ec2cc477e6c276a10cc18))
* **auth:** replace python-jose with PyJWT (algorithm-confusion CVE) ([ab215c8](https://github.com/sj-tech-sweden/stockwire-rental/commit/ab215c84153d12ecda27de53dcc826f962fa757b))
* **auth:** replace python-jose with PyJWT to close algorithm-confusion CVE ([6c45055](https://github.com/sj-tech-sweden/stockwire-rental/commit/6c450558702655cd94f53506fb2823098d0b13d6))
* **custom-fields:** restore prefill-product-cable route on stagewire branch ([98b300c](https://github.com/sj-tech-sweden/stockwire-rental/commit/98b300c02bbad3defd76c575a18ee77ce5e861db))
* **deps:** update dependency @quasar/app-vite to v3.10.3 ([8fc56ae](https://github.com/sj-tech-sweden/stockwire-rental/commit/8fc56ae61668e64cbfbabcacc6fdda0efe790134))
* **deps:** update dependency @quasar/app-vite to v3.10.3 ([a590ab1](https://github.com/sj-tech-sweden/stockwire-rental/commit/a590ab188ea8b960d920f6ec4d85951099dd775c))
* **deps:** update dependency alembic to v1.20.1 ([169969c](https://github.com/sj-tech-sweden/stockwire-rental/commit/169969c47eebb9ada5231eb2594f27d8457f892b))
* **deps:** update dependency alembic to v1.20.1 ([b5c0ca7](https://github.com/sj-tech-sweden/stockwire-rental/commit/b5c0ca724a1e5a85cdd88bfe530110e89e00bff8))
* **deps:** update dependency boto3 to v1.43.113 ([6e4cad0](https://github.com/sj-tech-sweden/stockwire-rental/commit/6e4cad04d1851ec68421ed01ae2ae6c9ccac389e))
* **deps:** update dependency boto3 to v1.43.113 ([88f0e24](https://github.com/sj-tech-sweden/stockwire-rental/commit/88f0e24ffb5783708b9b6d86385586cb5fb3ef41))
* **deps:** update dependency boto3 to v1.43.114 ([393dc3f](https://github.com/sj-tech-sweden/stockwire-rental/commit/393dc3fcf88554651b964f3c301f6b9ced3a4ff3))
* **deps:** update dependency boto3 to v1.43.114 ([97f1812](https://github.com/sj-tech-sweden/stockwire-rental/commit/97f181274e5a1588d2737e43ee2e12b0ba36b8c6))
* **deps:** update dependency boto3 to v1.43.115 ([057689b](https://github.com/sj-tech-sweden/stockwire-rental/commit/057689bf2834b5a1fc8d2072164601580a103f6b))
* **deps:** update dependency boto3 to v1.43.115 ([93f8daf](https://github.com/sj-tech-sweden/stockwire-rental/commit/93f8dafdd50c47eaa83048cbff850accb14bffb6))
* **deps:** update dependency boto3 to v1.43.116 ([8283cfa](https://github.com/sj-tech-sweden/stockwire-rental/commit/8283cfa9fd37f40849f25f3a8b108d0121bcd203))
* **deps:** update dependency boto3 to v1.43.116 ([b0b9078](https://github.com/sj-tech-sweden/stockwire-rental/commit/b0b90780b0b977569b79a6bac765e5654d992cd4))
* **deps:** update dependency boto3 to v1.43.117 ([aa7b0a9](https://github.com/sj-tech-sweden/stockwire-rental/commit/aa7b0a90e9f6c2e558e18d164e732612e052dee4))
* **deps:** update dependency boto3 to v1.43.117 ([4063d3f](https://github.com/sj-tech-sweden/stockwire-rental/commit/4063d3f028e4dc6f561f65c5f96bfedd970b9429))
* **deps:** update dependency boto3 to v1.43.118 ([ab79e7c](https://github.com/sj-tech-sweden/stockwire-rental/commit/ab79e7c5b8b6ce1c8e9863ac319d6484d3375f2b))
* **deps:** update dependency boto3 to v1.43.118 ([964a993](https://github.com/sj-tech-sweden/stockwire-rental/commit/964a993690e37fb75bc9e1cbecbb61102e801c8b))
* **deps:** update dependency fake-indexeddb to v6.2.6 ([655d76d](https://github.com/sj-tech-sweden/stockwire-rental/commit/655d76ddb3b4db3b48457b09ebe0898903a0ab70))
* **deps:** update dependency fake-indexeddb to v6.2.6 ([c02cbdc](https://github.com/sj-tech-sweden/stockwire-rental/commit/c02cbdc83c74d8e130094d940347040548b83858))
* **deps:** update dependency fastapi to v0.143.1 ([bd8bba0](https://github.com/sj-tech-sweden/stockwire-rental/commit/bd8bba0a797c9cb89a88ee75505c61dd74935a97))
* **deps:** update dependency fastapi to v0.143.1 ([ebb6474](https://github.com/sj-tech-sweden/stockwire-rental/commit/ebb647470304c8befe9dd25da54a0bc1ca4019fa))
* **deps:** update dependency fastapi to v0.143.2 ([386ecad](https://github.com/sj-tech-sweden/stockwire-rental/commit/386ecadea954d4daf358d1fb94e54655a811d49c))
* **deps:** update dependency fastapi to v0.143.2 ([5afebbc](https://github.com/sj-tech-sweden/stockwire-rental/commit/5afebbc31e543b923fcc86effe9f5fda0e9ffe0a))
* **deps:** update dependency fastapi to v0.143.3 ([2e0b2b2](https://github.com/sj-tech-sweden/stockwire-rental/commit/2e0b2b2ccb8f4f0d7fc26816b0c2ee8a987d7fb2))
* **deps:** update dependency fastapi to v0.143.3 ([f70748a](https://github.com/sj-tech-sweden/stockwire-rental/commit/f70748a30a7fa4a695c472a877a02c69f5135e32))
* **deps:** update dependency fastapi to v0.156.8 ([a45d34e](https://github.com/sj-tech-sweden/stockwire-rental/commit/a45d34e2615bd8aee4abfa642480829116160d34))
* **deps:** update dependency fastapi to v0.156.8 ([ecfe54f](https://github.com/sj-tech-sweden/stockwire-rental/commit/ecfe54f053fa2de25f71c8e6293a6ea07e0ee7c9))
* **deps:** update dependency pydantic-settings to v2.16.1 ([8d29306](https://github.com/sj-tech-sweden/stockwire-rental/commit/8d293066c790d39e0c12e0052270cae9b91e8c7c))
* **deps:** update dependency pydantic-settings to v2.16.1 ([8b1f9dd](https://github.com/sj-tech-sweden/stockwire-rental/commit/8b1f9dda82784a39fb5d758a2d20f46038b5693c))
* **deps:** update dependency quasar to v2.35.2 ([421b84c](https://github.com/sj-tech-sweden/stockwire-rental/commit/421b84ca37be97e76c07c2a14142183a65a84ad7))
* **deps:** update dependency quasar to v2.35.2 ([c2f905b](https://github.com/sj-tech-sweden/stockwire-rental/commit/c2f905b73dcdd6c518d31df65d9b65fbd77b1720))
* **deps:** update dependency ruff to v0.17.1 ([1d63bcf](https://github.com/sj-tech-sweden/stockwire-rental/commit/1d63bcf732aec027adf63181d30bac339d2b2603))
* **deps:** update dependency ruff to v0.17.1 ([7c1084c](https://github.com/sj-tech-sweden/stockwire-rental/commit/7c1084c3054b58987b87d865f125a5a5704c4064))
* **deps:** update dependency ruff to v0.17.2 ([2b6fbc4](https://github.com/sj-tech-sweden/stockwire-rental/commit/2b6fbc4c8d387b2e8f6acf0b1d73b87986a18b8e))
* **deps:** update dependency ruff to v0.17.2 ([b9da4dc](https://github.com/sj-tech-sweden/stockwire-rental/commit/b9da4dcd27a64cca354c9c2d788358131e0a161e))
* **deps:** update dependency sqlalchemy to v2.1.5 ([11c4e47](https://github.com/sj-tech-sweden/stockwire-rental/commit/11c4e47af0411521ebfb63173dfba8e6dac00d17))
* **deps:** update dependency sqlalchemy to v2.1.5 ([2061f51](https://github.com/sj-tech-sweden/stockwire-rental/commit/2061f515ced0474e8fd5d7503b4cba641ff4972f))
* **deps:** update dependency sqlalchemy to v2.1.6 ([6bad04b](https://github.com/sj-tech-sweden/stockwire-rental/commit/6bad04b92e061166fe2d631b2d6a1e20e65642ee))
* **deps:** update dependency sqlalchemy to v2.1.6 ([693cd69](https://github.com/sj-tech-sweden/stockwire-rental/commit/693cd692f251fac41e08e73561187b18cfccd3d9))
* **deps:** update dependency vue-i18n to v11.4.15 ([dc1dbc8](https://github.com/sj-tech-sweden/stockwire-rental/commit/dc1dbc89f83b32eaac786f86c91e61fe74e6b919))
* **deps:** update dependency vue-i18n to v11.4.15 ([8cd4f35](https://github.com/sj-tech-sweden/stockwire-rental/commit/8cd4f3556d7af7fdd3ef4759bdf549bf39239540))
* **deps:** update dependency vue-i18n to v11.4.16 ([d4a2d08](https://github.com/sj-tech-sweden/stockwire-rental/commit/d4a2d08f73929b5673dcef7f19642b5ba1ae390f))
* **deps:** update dependency vue-i18n to v11.4.16 ([931cdaa](https://github.com/sj-tech-sweden/stockwire-rental/commit/931cdaab4dcdfb4b1a3101f6d4b997f314ac0d79))
* **deps:** update frontend dependencies ([b65f27e](https://github.com/sj-tech-sweden/stockwire-rental/commit/b65f27ecfe16106923a1f304b2146219bb7e6105))
* **deps:** update frontend dependencies ([59091fc](https://github.com/sj-tech-sweden/stockwire-rental/commit/59091fc3d990f6b0e847c3adc8b8d5ef16f328d5))
* **e2e:** use companies API and company_id in scan device lifecycle test ([8d9c6a2](https://github.com/sj-tech-sweden/stockwire-rental/commit/8d9c6a2bc54efb39cd5787806de020ff4511ee16))
* **labels:** make Brother QL-560 printing work and add layout controls ([2148c30](https://github.com/sj-tech-sweden/stockwire-rental/commit/2148c303776b7a5840ac48c380ca2385bca0c635))
* **labels:** make Brother QL-560 printing work and add layout controls ([0632cf1](https://github.com/sj-tech-sweden/stockwire-rental/commit/0632cf16be0128c4dd27d9a93f11fe2b88f8c1a4))
* **labels:** remove unused usesBrotherProfile variable ([ce012b2](https://github.com/sj-tech-sweden/stockwire-rental/commit/ce012b20dc7eed2fdbe44d616fd1661edbd628a3))
* **release:** categorize renovate and dependabot updates as dependencies ([994bf52](https://github.com/sj-tech-sweden/stockwire-rental/commit/994bf524592407ba7f8866aca3d06a039115d995))
* **release:** categorize renovate and dependabot updates as dependencies ([d30e6cb](https://github.com/sj-tech-sweden/stockwire-rental/commit/d30e6cb3b901272185a0ee167a3561698b9a22fc))
* **release:** use RELEASE_PLEASE_TOKEN PAT for release-please ([9f09eb8](https://github.com/sj-tech-sweden/stockwire-rental/commit/9f09eb82f9d04d133a8044b598703c66c90ed65d))
* **release:** use RELEASE_PLEASE_TOKEN PAT for release-please ([06067aa](https://github.com/sj-tech-sweden/stockwire-rental/commit/06067aab8697920f6fcae4f7ada35734eb2f1fa2))
* resolve CI and test breakage from legacy customer removal ([59f9c73](https://github.com/sj-tech-sweden/stockwire-rental/commit/59f9c73b37fb454516be834e70949d45fc124e72))
* **settings:** document empty except on fx-rates parse fallback ([8138200](https://github.com/sj-tech-sweden/stockwire-rental/commit/813820077ad7a17dd898991f152a5d6ffca7751b))
* **settings:** remove unused stagewire vars and document empty excepts ([7a699c4](https://github.com/sj-tech-sweden/stockwire-rental/commit/7a699c46f0eb9c6aa171dba4309f2ec223fe755c))
* **tests:** update backend tests for legacy customer removal ([88b9ec8](https://github.com/sj-tech-sweden/stockwire-rental/commit/88b9ec85608e2dc2aeafab88ba3f206e12d18e8a))


### Miscellaneous

* **deps:** bump serialize-javascript ([b66d730](https://github.com/sj-tech-sweden/stockwire-rental/commit/b66d730822b4bf878bcdfa36e452a64cc46956ec))
* **deps:** bump serialize-javascript from 7.1.1 to 7.1.2 in /frontend in the npm_and_yarn group across 1 directory ([9431312](https://github.com/sj-tech-sweden/stockwire-rental/commit/94313120c2d8a01d6cc7807a5ccefe58ac05ab55))
* **deps:** bump source-map-js ([51b5dc9](https://github.com/sj-tech-sweden/stockwire-rental/commit/51b5dc97f9b705201ee349bd21ae77278c6634e1))
* **deps:** bump source-map-js from 1.2.1 to 1.2.2 in /frontend in the npm_and_yarn group across 1 directory ([6f261fc](https://github.com/sj-tech-sweden/stockwire-rental/commit/6f261fc0ec02ae220ab16622a784ae54969de240))
* **deps:** bump vite ([c1995fd](https://github.com/sj-tech-sweden/stockwire-rental/commit/c1995fdcd4d5fde1f5d39f89d4d5706e988df0f8))
* **deps:** bump vite from 8.3.0 to 8.3.4 in /frontend in the npm_and_yarn group across 1 directory ([d19270f](https://github.com/sj-tech-sweden/stockwire-rental/commit/d19270f9867466ca035fd580531ecf36d860b790))
* **release:** correct version manifest to 0.19.2 ([87fb378](https://github.com/sj-tech-sweden/stockwire-rental/commit/87fb378bcf8e51e545c0e15c5b4364e8b989ad45))
* **release:** correct version manifest to 0.19.2 ([85b0b59](https://github.com/sj-tech-sweden/stockwire-rental/commit/85b0b595bf5d6660c50d6ed88eec914dacc2d18d))
