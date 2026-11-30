# Data

Twenty-one openly licensed files, seven of each kind: text, images and PDFs.
`dev/` (15 files) is what the loop scores. `test/` (6 files) is hidden from the agents and checked only at milestones.
Its list is in `test/README.md`, which the agents never see either, so they do not know which files are hidden.
Each folder's `SHA256SUMS` pins its files, and `bench.py` checks them on every run.

Text files longer than 4 MiB are cut at the last line break before 4 MiB, which keeps each run quick.
Since DEFLATE only looks back 32 KB, a longer file would change the score very little.
Images are stored raw because PNG and JPEG are already compressed. The PDFs cover the opposite case:
data that is mostly compressed already, where the gains are small.

## How the files were split

The hidden files must be like the practice files, or a result on one set says little about the other.
So before round 1, every file was measured with zopfli, a thorough encoder: how much smaller than zip -9 it gets,
and how long it takes in zip -9's times ([`docs/calibrate.py`](../docs/calibrate.py), last column below).
Then each kind gave 5 files to practice and 2 to hidden, by two rules:

- The practice files hold each kind's slowest file, and the files with its smallest and largest gain.
  So no hidden file is an extreme the agents never saw. That matters most for time: an encoder tuned only on
  easy files can be fast on them and slow on harder ones.
- Each hidden file has practice files of its own sort: a book beside books, a table beside tables,
  a Kodak photo beside Kodak photos, a government PDF beside government PDFs.

The Kodak photos are all the same size and take about the same time, so their order by time is mostly noise.
Over each whole set, zopfli is 6.25% smaller than zip -9 on the practice files and 5.56% on the hidden ones.

## dev

| File | What it is | Source | License | Changes | zopfli: smaller, time |
|---|---|---|---|---|---|
| `image/blue-marble.ppm` | Photo: The Blue Marble, Apollo 17, AS17-148-22727 | [NASA Image Library](https://images.nasa.gov/details/as17-148-22727) | Public domain ([NASA media guidelines](https://www.nasa.gov/nasa-brand-center/images-and-media/)) | Medium JPEG decoded to raw RGB (PPM) | 4.46%, 20.85x |
| `image/earthrise.ppm` | Photo: Earthrise, Apollo 8, AS08-14-2383 | [NASA Image Library](https://images.nasa.gov/details/as08-14-2383) | Public domain ([NASA media guidelines](https://www.nasa.gov/nasa-brand-center/images-and-media/)) | Medium JPEG decoded to raw RGB (PPM) | 7.79%, 14.49x |
| `image/kodim01.ppm` | Photo: a red door and wall | [Kodak test images](https://r0k.us/graphics/kodak/) | Released by Kodak for unrestricted use (see note) | PNG decoded to raw RGB (PPM) | 11.14%, 7.45x |
| `image/kodim03.ppm` | Photo: hats | [Kodak test images](https://r0k.us/graphics/kodak/) | Released by Kodak for unrestricted use (see note) | PNG decoded to raw RGB (PPM) | 9.93%, 7.79x |
| `image/kodim23.ppm` | Photo: two parrots | [Kodak test images](https://r0k.us/graphics/kodak/) | Released by Kodak for unrestricted use (see note) | PNG decoded to raw RGB (PPM) | 7.19%, 7.54x |
| `pdf/cdc-mmwr.pdf` | CDC Morbidity and Mortality Weekly Report, Vol. 73 No. 1 | [cdc.gov](https://www.cdc.gov/mmwr/volumes/73/wr/pdfs/mm7301-H.pdf) | Public domain (US government work) | None | 0.93%, 6.40x |
| `pdf/f1040.pdf` | IRS Form 1040 (2025) | [irs.gov](https://www.irs.gov/pub/irs-pdf/f1040.pdf) | Public domain (US government work) | None | 1.75%, 8.31x |
| `pdf/i1040gi.pdf` | IRS Form 1040 instructions (2025) | [irs.gov](https://www.irs.gov/pub/irs-pdf/i1040gi.pdf) | Public domain (US government work) | None | 0.55%, 15.79x |
| `pdf/loper-bright.pdf` | US Supreme Court opinion, Loper Bright Enterprises v. Raimondo (2024) | [supremecourt.gov](https://www.supremecourt.gov/opinions/23pdf/22-451_7m58.pdf) | Public domain (US government work) | None | 0.29%, 7.42x |
| `pdf/nist-csf-2.pdf` | NIST Cybersecurity Framework 2.0 (CSWP 29) | [nist.gov](https://nvlpubs.nist.gov/nistpubs/CSWP/NIST.CSWP.29.pdf) | Public domain (US government work) | None | 0.41%, 7.65x |
| `text/countries.geojson` | Country borders as GeoJSON | [datasets/geo-countries](https://github.com/datasets/geo-countries), from [Natural Earth](https://www.naturalearthdata.com/about/terms-of-use/) | Public domain | Cut to 4 MiB | 22.25%, 11.31x |
| `text/don-quixote.txt` | Don Quixote, Miguel de Cervantes (Spanish) | [Project Gutenberg #2000](https://www.gutenberg.org/ebooks/2000) | Public domain in the US; [Project Gutenberg License](https://www.gutenberg.org/policy/license.html) included in the file | None | 4.91%, 8.74x |
| `text/les-miserables.txt` | Les Miserables, Victor Hugo (English, translated by Isabel F. Hapgood) | [Project Gutenberg #135](https://www.gutenberg.org/ebooks/135) | Public domain in the US; [Project Gutenberg License](https://www.gutenberg.org/policy/license.html) included in the file | None | 4.67%, 11.90x |
| `text/sqlite3.c` | SQLite 3.46.0 source code | [sqlite.org](https://www.sqlite.org/2024/sqlite-amalgamation-3460000.zip) | [Public domain](https://www.sqlite.org/copyright.html) | Cut to 4 MiB | 4.77%, 13.65x |
| `text/unicode-data.txt` | The Unicode Character Database's main table, version 16.0.0 | [unicode.org](https://www.unicode.org/Public/16.0.0/ucd/UnicodeData.txt) | [Unicode License v3](https://www.unicode.org/license.txt) | None | 12.64%, 13.81x |

**Note on the Kodak images:** they are the standard test set in image compression research. The page that hosts them states its
understanding that Kodak released them for unrestricted usage. There is no formal license text.
