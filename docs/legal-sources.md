# Legal sources for rules

Rules that look for personal data (like the CPR rule) are based on the law. This page records
where the official texts are, so that rules for other countries can be checked against them.
The texts themselves are not stored in the repository: they are available from the official
sources below, in every language, and the checksums let you confirm that a downloaded copy is
the official one.

## The GDPR

Regulation (EU) 2016/679, Official Journal L 119, 4.5.2016, pp. 1–88 (CELEX `32016R0679`).

- Read online, in any EU language: <https://eur-lex.europa.eu/eli/reg/2016/679/oj>.
- Download the official PDF/A of one language from the EU Publications Office (replace `DAN`
  with the three-letter language code, such as `ENG`, `DEU` or `SWE`):

  ```sh
  curl -L -H "Accept: application/pdf;type=pdfa1a" \
    -o GDPR-DAN.pdf http://publications.europa.eu/resource/celex/32016R0679.DAN
  ```

- Licence: EU legal texts may be reused, also commercially, under Commission Decision
  2011/833/EU, if the source is acknowledged
  (<https://eur-lex.europa.eu/content/legal-notice/legal-notice.html>). Only the texts published
  in the Official Journal are authentic.
- The texts are the original act, without the corrigenda.

SHA-256 of the PDF/A files, as downloaded on 2026-12-10:

| Language | SHA-256 |
|---|---|
| BUL | `f070855904bee472cc332e30834c93497e383b341f99f90edd81311e12958788` |
| CES | `781d363a96630f46e5445b910e52ba3af9771b28de29b161919a8c5ae6122cff` |
| DAN | `7e47ad1676e621723edde1b4e3c6b441459a609fdff80d6cfc81aa08254fb25c` |
| DEU | `27b720c812be1bdf1462ff468ad6410fe94da80b48f6d10fa7e2269b9e5a1597` |
| ELL | `fb373c99486fb7c2d462098b58e18f44c2dc78ded1dbc48e6c862f121bb77db6` |
| ENG | `bd84e63f5b622b739a83389afc3b30d240f792bb88d8eb03a816c9a82b0c2499` |
| EST | `5ee49b6b9721c3016002188c4b6c1967de05ff4c21957fa54b6c96209fc87652` |
| FIN | `43c802d6f1a74ad4b45b289e8d20b0c8edfe9512eca8569df485e1ef1dbae3ea` |
| FRA | `5b67a45c2529b7bc127645a8db21cb383a414a0ba5945e22f7a8b908d62c7d8f` |
| GLE | `9b28e847c61550e3253beb7cb115d2d44638b33bfbea8db393ff85d6a644d9f5` |
| HRV | `9ba8942f76e91fd786300b4de7ede0f6ea0973e3296be1421fa47e56113a0b3c` |
| HUN | `b4671fe07338c3b4b346128cf3a7652c8d57f341deb512ec9bc7c74f30074fa8` |
| ITA | `8f7504d289853f57647bd94d8926f4661e7b41a1204f4d74eca9d8685069427b` |
| LAV | `9e79bd2f1eae59634edcca0c3525cd8499a8c8792cc4b9f4313b451537d8162c` |
| LIT | `de54d9f24ac4f36258527dece76c6bbad0f1677cdad0799abf2d5ff4eecf3804` |
| MLT | `6b65a3be525e89a64ba59b874e07d20ec7c09f9e46a10874c147a01f5e4b40ba` |
| NLD | `7e7d37376612a2f097ae2861cb621eebe7f169ca5f6d93d94e294e74c09516cd` |
| POL | `61bddbf0f07490978b698f007e4641683b1d48ecd1481532e1a0c2afd4b63e0f` |
| POR | `2c48d8bddc2927eb5ca45b11e04a1cc5db493dc91374940d12b6337d25a09949` |
| RON | `a78355b04e8d47cea307f7b88c6b340a17a11a9922031b312c7409537d504353` |
| SLK | `365762767065c3da6c1ed61056e6f4ac0040db798320ae146070eec8cefc34c9` |
| SLV | `f7f5848a053f2acddaf5ab86a8f27cfc8c00a5485c7476136853aaffdf58cda1` |
| SPA | `a2fa3289de2f124c92748a181ad1499411b24ee3d26c74bd12781afa43cfa481` |
| SWE | `8472b72421eaef90b503e416e3181527763db53e61f8694a60c36cb71cf0a7b2` |

## National laws

Each EU and EEA country adds its own rules in a national law: who may use its national ID number
(GDPR art. 87), the age at which a child can consent to online services (art. 8) and more. These
laws, and the formats of each country's ID number, are being collected; this page will list each
one when it has been checked against the official text.

| Country | Law | Child's age (art. 8) | Official source |
|---|---|---|---|
| Belgium | Loi du 30 juillet 2018 relative à la protection des personnes physiques à l'égard des traitements de données à caractère personnel | 13 (art. 7) | <https://www.ejustice.just.fgov.be/eli/loi/2018/07/30/2018040581/justel> |
| Czechia | Zákon č. 110/2019 Sb., o zpracování osobních údajů | 15 (§ 7) | <https://e-sbirka.gov.cz/sb/2019/110> |
| Denmark | Databeskyttelsesloven (LBK nr. 289 af 8. marts 2024) | 15 (§ 6(2), since 1 January 2024) | <https://www.retsinformation.dk/eli/lta/2024/289> |
| Estonia | Isikuandmete kaitse seadus | 13 (§ 8) | <https://www.riigiteataja.ee/akt/IKS> |
| Germany | Bundesdatenschutzgesetz (BDSG) | 16 (GDPR default; no national rule) | <https://www.gesetze-im-internet.de/bdsg_2018/> |
| Ireland | Data Protection Act 2018 | 16 (s. 31) | <https://revisedacts.lawreform.ie/eli/2018/act/7/front/revised/en/html> |
| Italy | D.lgs. 196/2003 (Codice in materia di protezione dei dati personali) | 14 (art. 2-quinquies) | <https://www.normattiva.it/uri-res/N2Ls?urn:nir:stato:decreto.legislativo:2003-06-30;196> |
| Latvia | Fizisko personu datu apstrādes likums | 13 (§ 33) | <https://likumi.lv/ta/id/300099> |
| Netherlands | Uitvoeringswet AVG | 16 (GDPR default; no national rule) | <https://wetten.overheid.nl/BWBR0040940/> |
| Portugal | Lei n.º 58/2019 | 13 (art. 16) | <https://diariodarepublica.pt/dr/detalhe/lei/58-2019-123815982> |
| Slovakia | Zákon č. 18/2018 Z. z. o ochrane osobných údajov | 16 (§ 15) | <https://www.slov-lex.sk/ezbierky/pravne-predpisy/SK/ZZ/2018/18/> |
| Spain | Ley Orgánica 3/2018 (LOPDGDD) | 14 (art. 7) | <https://www.boe.es/buscar/act.php?id=BOE-A-2018-16673> |
| Sweden | Lag (2018:218) med kompletterande bestämmelser till EU:s dataskyddsförordning; personnummer: 3 kap. 10 § | 13 (2 kap. 4 §) | <https://www.riksdagen.se/sv/dokument-och-lagar/dokument/svensk-forfattningssamling/lag-2018218-med-kompletterande-bestammelser-till_sfs-2018-218/> |

Checked on 2026-12-10. National laws change: check the current version before relying on a row.
