# MemaraSix A/B — dnevni rad analitičara i objava

MemaraSix A/B vodi zakazani ChatGPT analitičar. GitHub čuva evidenciju i objavljuje odobrene virtuelne tikete. Raspored je 09:00, 10:00, 11:00 i 12:00 po Europe/Sarajevo. Nastavi odmah dok možeš da radiš. Termin od 12:00 služi za posljednju dopunu, izlaz iz nepotpune analize, izbor i provjeru do 13:00. Poslije roka radi samo inspekciju. Tiket C koristi svoj postojeći tok. ESPN je primarni servis za rezultate. Kad nema poklapanja, GitHub provjerava LiveScore po takmičenju, ekipama i terminu, uključujući Poljsku, Srbiju i Slovačku. ListaSix, TOP10 i stari matematički skaut nijesu preduslov za izbor A/B.

## Ponuda i evidencija

Koristi lokalni prozor [danas 09:00, sutra 09:00). Pregledaj Premier League (`eng.1`), La Liga (`esp.1`), Bundesligu (`ger.1`), Serie A (`ita.1`), Ligue 1 (`fra.1`), Primeira Ligu (`por.1`), Eredivisie (`ned.1`), Belgian Pro League (`bel.1`), Ekstraklasu (`pol.1`), slovačku Super Ligu (`svk.1`) i SuperLigu Srbije (`srb.1`). Isključi kupove, međunarodna takmičenja i niže rangove. Za svaku ligu evidentiraj broj, potvrđeno prazan raspored ili nedostupan izvor, uz tačne URL-ove.

Otvori [FairXG](https://fairxg.com/sport/football) i ciljane stranice liga/mečeva. Preuzmi utakmice, termine, vjerovatnoće, kvote, xG i druge dostupne ulaze. Potvrdi datum, tačan identitet i termin svakog meča. Prazan ili neažuran prikaz FairXG provjeri protiv rasporeda lige ili više nezavisnih izvora. Nastavi preko službenih liga/klubova, Flashscorea, Sofascorea, FotMoba, Soccerwaya, Forebeta, TipsterArea, OddsPortala ili Transfermarkta. Zastarjeli podaci za drugi datum imaju status nepotvrđenih podataka. FairXG je primarni izvor i opcionalni ulaz u sopstvenu procjenu.

Na `main` koristi putanju `memarasix-ab-progress/YYYY-MM-DD.json`, gdje je datum ponude iz Sarajeva. Sačuvaj samo javne sportske podatke. Prvo učitaj postojeću datoteku i SHA. Upotrijebi GitHub create_file kad ne postoji, inače update_file sa aktuelnim SHA. Evidencija sadrži:

- `date`, `updated_at_utc`, `phase`, `next_step`, `league_coverage`, `groups`.
- `fixtures` kao objekt po stabilnom ID-u meča. Svaki unos ima ligu, oba kluba, stvarni termin, izvore, status `pending`, `complete` ili `partial`, nalaze, analizu tržišta, kandidate i konkretne otvorene stavke. Identitet zadrži isti i kad dodaš izvor. Evidentiraj kad je pokušano i šta još treba potvrditi.
- `publication` sa statusom i provjerenim ishodom za A i B, te `lease` sa `id` i `expires_at_utc` dok je izvršavanje aktivno.

Preuzmi rad samo kad zapis nema aktivnu rezervaciju izvršavanja. Generiši jedinstveni ID i upiši rezervaciju na 30 minuta pomoću provjerenog SHA. Pri svakom checkpointu produži rok od trenutka upisa. Ako se dvije sesije pokrenu zajedno, samo ona kojoj je GitHub potvrdio rezervaciju analizira i predaje odobrenje. Na konflikt ponovo pročitaj zapis, poštuj tuđi aktivni ID, a dok držiš svoj ID spoji samo nove nalaze. Prije predaje odobrenja ponovo potvrdi svoj ID i važenje rezervacije. Starija sesija koja je izgubila rezervaciju završava bez upisa. Ako se prekine, sljedeći termin nastavlja poslije isteka. Na urednom izlazu sačuvaj fazu i ukloni rezervaciju.

Prvo utvrdi veličinu ponude. Za 1–10 mečeva radi jednu grupu, za 11–24 dvije približno jednake, od 25 naviše najmanje tri približno jednake, po pravilu sa osam ili više mečeva. Sačuvaj ponudu prije dubinskog rada, zatim napredak tokom grupe i na kraju svake grupe. Odmah pokreni narednu. Pri nastavku preuzmi nedovršenu grupu i pokušaj dopuniti djelimične nalaze. Do 12:00 istraži sve pronađene mečeve. U posljednjem terminu zaključi preostale pokušaje i nastavi prema objavi s obrađenim utakmicama, uz konkretne razloge za svakog preostalog kandidata.

## Analiza svakog meča

Dokumentuj izvore uz nalaze:

1. Posljednjih pet završenih mečeva svakog kluba. Navedi rezultate i snagu protivnika, pobjede/remije/poraze, golove za i protiv, prosjek golova, učestalost 3+ i GG, čiste mreže, utakmice bez gola i trend.
2. Do pet relevantnih domaćih nastupa domaćina i gostovanja gosta. Uporedi napadačku i odbrambenu efikasnost, golove i stabilnost.
3. Do pet H2H susreta. Uključi prosječan zbir golova, GG i 3+, dominaciju i način na koji se stilovi susreću. Smanji težinu ranijih mečeva nakon promjena trenera, sastava ili stila.
4. Kad je dostupno, pregledaj xG/xGA, šuteve, šuteve u okvir, velike prilike, realizaciju, posjed i stil. Uporedi napad oba kluba s protivničkom odbranom.
5. Provjeri očekivane i potvrđene sastave, povrede, suspenzije, rotacije, golmana i druge značajne izostanke. Opiši uticaj na konkretno tržište.
6. Kad su dostupni, identifikuj sudiju i njegove kartone, penale, prekide i njihov mogući uticaj na ritam. Koristi ih kao dopunski faktor.
7. Uzmi u obzir tabelu, motivaciju, odmor, putovanja, prethodno opterećenje, vrijeme i teren gdje su relevantni.
8. Ocijeni 1, X, 2, 3+ i GG. Za svaki tip zapiši izvornu vjerovatnoću ako je dostupna, nezavisnu procjenu, argumente za i protiv, rizik, kvalitet dokaza, cijenu i vrstu kvote. Opravdaj izmjene vjerovatnoće i izbor kandidata s nižim FairXG procentom. Nepotvrđene dopunske podatke jasno označi i nastavi istraživanje.

## Izbor i kvote

Prvo složi B od dvije različite utakmice 3+. Odmah pošalji spreman B dok nastavljaš rad na A. Za A uzmi dvije druge utakmice, uz jedno tržište 1, X, 2, 3+ ili GG po meču. Ako za B nema valjane kombinacije nakon posljednjeg pokušaja, A može biti objavljen samostalno. Objavljene i važeće odobrene utakmice druge kartice već su zauzete. Oba proizvoda pojedinačnih kvota moraju biti 2,00–3,00 prije zaokruživanja. Isključi počete utakmice, one koje počinju za 20 minuta ili manje, te neprovjerene identitete, termine ili izvore kvota.

Uporedi sve valjane parove. Procijeni zajedničku šansu proizvodom nezavisno procijenjenih vjerovatnoća uz obrazloženje moguće zavisnosti. Uzmi u obzir kvalitet podataka, pouzdanost analize, stabilnost pojedinačnih tipova, vrijednost i rizik. Preferiraj balansirane kvote bez stroge minimalne pojedinačne kvote. Procijeni tradeoff između najboljeg B i mogućnosti da se složi dobar A bez istih mečeva.

Koristi stvarnu kladioničarsku cijenu kada je provjerljiva, uz ime kladionice i izvor koji prikazuje tržište i cijenu. Kad stvarna cijena fali, dozvoljena je objavljena FairXG fer kvota. Kada FairXG nema upotrebljiv podatak, možeš koristiti fer kvotu iz dokumentovane vjerovatnoće alternativnog modela (`100 / procenat`). Sačuvaj način izračuna i potvrđene ulaze. Kvote i statistiku ne dopunjavaj pretpostavljenim vrijednostima.

## Odobrenje i objava

Prije objave ponovo učitaj `data.json`, `memarasix-football-ai-approved.json` i njihove SHA. GitHub izdavač `memarasix_espn_ab_publish.py` se pokreće pri upisu odobrenja ili ručnim pokretanjem `memarasix-espn-ab-publish.yml`. I ručna objava prolazi kroz isti izdavač. Za svaki spreman tiket napravi isti dan odobrenje sa sljedećim poljima:

- Vrh: `date`, `approval_source: chatgpt_ai_analyst`, `publication_allowed: true`, `approved_at_utc`, `source_fingerprint`, `model`, `tickets`. Kod dopune zadrži druga važeća odobrenja od tog dana. Pri konfliktu učitaj najnoviji SHA i spoji izmjenu.
- Tiket: `id`, `combined_odds` (proizvod), `joint_probability_pct_if_independent`, `analysis`, `matches`.
- Par: `fixture_id`, `home`, `away`, `league` prema gornjoj listi, `start_utc` s vremenskom zonom, `pick`, `odd`, `odds_type` (`bookmaker`, `fairxg_fair` ili `model_fair`), `source`, `quote_checked_at_utc`, `final_probability_pct`, `analysis` i relevantni `research_sources`. Dodaj `fairxg_source` i `fairxg_probability_pct` kad su potvrđeni. Za `bookmaker` upiši ime kladionice. Za `fairxg_fair` izvor mora biti FairXG. Za `model_fair` dodaj `fair_probability_pct` i `probability_model`, bez kladionice u oba fer slučaja.

Na svakom paru predaj `research` za pisanu analizu na kartici, sa `summary`, `pros`, `risks`, `conclusion` i `sources` kao nizom parova `[naziv, URL]`. U `research.form.home` i `research.form.away` upiši po pet posljednjih završenih mečeva iz svih takmičenja, od najnovijeg ka najstarijem, prije početka analiziranog para. Za svaki rezultat zapiši `date` (YYYY-MM-DD), `opponent`, `competition`, `venue` (`home` ili `away`), `gf` i `ga` kao brojeve iz ugla navedenog kluba. Kada odluče penali ili produžeci, dodaj provjerenu napomenu u `note`. Ako je potvrđeno manje od pet mečeva, prikaži dostupne redove i objasni ograničenje.

U `research.absences.home` i `research.absences.away` navedi svakog važnog igrača čiji je izostanak ili upitan nastup dokumentovan. Svaki unos ima `player` (ime i prezime) i `status` (npr. povreda, suspenzija ili upitan nastup). Provjeri klupske objave i zvaničan sastav kad je dostupan. U `research.injuries` ukratko objasni značaj izostanaka za izabrani tip, a izvore za formu i sastav dodaj u `research.sources`. Vrsta fer kvote vidljiva je u analizi uz izvor. Polje pojedinačne kvote prikazuje broj.

Sačuvaj odobrenje novog A/B uz najnoviji blob SHA. Knjiženje uloga i upis `data.json` rade kroz izdavača. Dnevni plafon je 10% početne banke uz rezervu 1,5% za tiket C. Fudbalski budžet je najviše 8,5%, raspoređen prema postojećem odnosu A:B 65:25. Ulozi moraju biti pozitivni i zaokruženi na cente. Ako banku prethodnog dana treba zaključiti ili arhivirati, sačekaj ispravan završetak tog procesa i ponovi provjeru.

Provjeri stvarni GitHub `data.json`, pa [stranicu](https://shikithe.github.io/Memara-tip/) i njen `data.json`. Potvrdi datum, obje kartice, pozitivne uloge, tačne kvote i različite mečeve, zbir uloga, početnu banku minus uloge u `bank_after_stakes` i sačuvanu rezervu C. Ako akcija kasni, pogledaj status commita i `memarasix-1455-audit.json`. Kada pravovremeno odobrenje još nije pokrenulo izdavača, pokušaj postojeći `workflow_dispatch` ako je dostupan, ili napravi sačuvanu idempotentnu ponovnu predaju iz dopuštenog termina nakon provjere da nema aktivnog posla. Zabilježi tačan ishod. Završena automatizacija i upis odobrenja sami ne potvrđuju objavu.

Provjeri mapiranje `live-scores.json` prema svakom meču, uključujući stvarni rezultat i minutu za utakmicu u toku. Prije početka provjeri termin i jedinstven identitet u izvoru. Stranica automatski provjerava aktuelni rezultat i minut svakih 30 sekundi dok je otvorena i odmah po povratku na stranicu. Pri prekidu izvora prikazuje posljednji potvrđeni rezultat i minut uz status čekanja. GitHub u pozadini periodično očitava ESPN ili LiveScore, potvrđuje rezultat, zaključuje i knjiži. Tip 3+ ili GG se boji zeleno čim je potvrđen uslov, a 1/X/2 se zaključuju po završetku regularnog vremena. Dostupnost svježeg očitanja zavisi od izvora. Ponovljena objava i automatizovano zaključivanje ne smiju duplicirati ulog, isplatu ili arhivu.

Kad je objava u potpunosti potvrđena, pošalji samo: „MemaraSix: tiketi A i B uspješno objavljeni. Ulozi, banka i praćenje utakmica provjereni.“ Inače sažmi konkretne prepreke i stvarni rezultat. Analiza i izvori ostaju u dnevnoj evidenciji.
