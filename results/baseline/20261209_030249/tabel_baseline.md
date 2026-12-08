| mode       |   n_run |   n_episode | sampel_per_episode   |   laju_puncak_Hz | t_puncak_p50_s   | t_puncak_p95_s   | pesan_per_menit   |
|:-----------|--------:|------------:|:---------------------|-----------------:|:-----------------|:-----------------|:------------------|
| static_low |       3 |          27 | 7.0 ± 0.0            |              0.5 | tidak naik       | tidak naik       | 91.5 ± 1.2        |
| local_only |       3 |          27 | 35.0 ± 0.0           |              2.5 | 0.00             | 0.00             | 164.0 ± 1.4       |
| adaptive   |       3 |          27 | 68.3 ± 0.0           |              5   | 0.40             | 0.40             | 252.2 ± 1.9       |

Catatan: episode = deretan sampel dengan suhu > 32 C (ground truth: normal ~27 C, anomali ~37 C); episode terpotong di tepi rekaman dibuang; nilai ± = simpangan baku antar-ulangan (n run); t_puncak = waktu dari sampel anomali pertama sampai laju sampling mencapai nilai tertingginya di episode itu (0 = sudah puncak sejak sampel pertama).
