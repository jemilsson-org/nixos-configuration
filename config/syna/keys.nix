# services.syna.ssh.userKeys data, separated from machine config so every
# host that imports the syna module shares the same source of truth.
#
# Each entry pairs a key string with either:
#   - attestation = ./attestations/<bundle>.syna  (syna verifies on every
#     activation that the key chains to a hardware root)
# or
#   - waiver = { justification; expires; }        (explicit, expiring
#     exception that emits an audit-marker log line at build + activation)
#
# Adding a new key without one of these will fail eval. To stop using a
# key, remove the entry; do not "comment out" by setting both fields.
{
  jonas = [
    {
      key = "ssh-rsa AAAAB3NzaC1yc2EAAAADAQABAAACAQC8KXv9W2nvQNpiECqIImuvP2gxbrbMkKRUg53pBFCS/uHuWA8NodOmZo+DHPdzdHCoq7q6fnptdL9xhMgcPuOAnDmL0/oYzZmRa1c0kzag09FL3c4sWVrcNWiNYd7BAMi+Gq7OnQv6QNJ+8NDHyf6HTGKg2GnFTNIi/7rsxaiQwJrLBnMpOs61Vo1rxH9I2HQUY3Dfm3qOu0pAXogc5etxcXWm/8rW/URb6svpKEtwr8zvSgT2WxI0+7sWepRN8WXsvtLXp1vbbVU7r3pBjyFaDpxHrCUCX8HSaZ/l1JL+AuBR6wzqw0Zc6zavYTKmORhxYjn3v1ZlFmUeYXA3OMlN7UopiSGm/BgYekF7PnSFwXcKK5EsPszftHSVzGdW6ULvAbP/g2ItShEeRehEK3yJ/m1cPHQKstrz6P3+NmswYJmNxoSvnKQDaLp8qgMiLqXA47uNE7hh2aOrQpphOsKPbfMGg/ec0+uJoTrC2dHlb5fB9tzgRnUTWs0uXmGb/uYrgeNbIlStEaL5iPzTyfCJYS7eoo69k1vykYyMpfiyjR4dECZ/6GpbNhifr4AW0nhlXR6dva6MwdmgD9C0nHrHJTz6WMfebqe+b9I/G7iUrQeWKy6SEC9UcMFFMD0+2soW08268DAEU7PR+U+Kjoc94OfZtsfmXDNO5kDnuTEh7Q== cardno:000605761294";
      waiver = {
        justification = "OpenPGP smartcard attestation flow not yet wired in syna";
        expires = "2027-02-07";
      };
    }
    {
      key = "ssh-rsa AAAAB3NzaC1yc2EAAAADAQABAAACAQDQiZaFSIJLhOrKnPXH/w6nZobfFT7CTgrHTKzgXvnIUa5wSg0xMI9TrDIJEFp4bR2BaMf1d/IMzR2mKhdQDTxoOZ9kl/mg1ceERCGMNO6J68PB9CGRPDGbLE+kMRKz/29A7nb18KpxGvb28ppt12ajELb1UNU4CTKRruMSARKRStUkDseKETbEWYebgBt2P9sLB4qUGl+3lsCumAvdQoUtoR3UP0ekBqRu+o351eNbzH/Yp1MGmRXCLXXNWHovP9kYBPxdAOEhoMegKqM9V9HiK7mud4wcji67LUpkVRFyP72CrwHNz6vhLOPfIzWR168mjHmnxyDSMyJlzyXm6uCEPcVrX7qJUWZQSywmYAQ5uLV8RDfrqcjzbc+plwJvzsB3WVmu9AFL4rixS8E5Cx+NroX6IUIDFxTZVah5b2cWe55E7W2Z5Ly4/gx2mmgEKC+ay7MhxqIErXsooeDOeXv/l7KrTi/zvHl0zmPLXqwxNfOcDeOpPiU6xtarvojzkrnWk0zOt+m9GOZ4pjwr4IFNmKFKossxKxX88+Q2aJW19nagpwtxnB0xRJyvb9VZf0OuzeTwcPfNNUlIvZBC9+jkVRRK/SX/fs28u6dINVHkqAPUHfXtw13iPdq6sVAMrpdDcNzRYiuH0oArbvGdNfF4IMjOj4Y8EX9GLzyKjUW5gw== cardno:00050000657A";
      waiver = {
        justification = "OpenPGP smartcard attestation flow not yet wired in syna";
        expires = "2027-02-07";
      };
    }
    {
      key = "ssh-rsa AAAAB3NzaC1yc2EAAAADAQABAAACAQC9W1u2xJj0XTyWckww3uPctzpEPo3OZvf+rg7tnk1aSJ4HGX7nJLYdeUfgLe7M0PhvWPJpFP9Jw6EYFmWavqdMQ4k7V2fG44FvRrOczwrpJxSE0YiHtFYa1RCNv6R4cuv5c0agXA8cPNVKAFoRxodhJb/+XWhaNAG0nbA5yoXMymcgQDCZKuoA52b47ay4Ff1QA/jkoM6PGIrBZdNypOTCoLsYealiAokDTTsMPJYQQ76LRKkpM9ysJTkaKsh6OtiOfH0cW5KHTkA5qwh/wDb/0VPZBAy7+J9YiU4zO021A0+JsFe4Gnzr3vGITO/R+RiQoQuzp5UsdeRQylQN97Pe3W6Um57r7is9D8km5ndb/J/mGuZZn7PFQfoFNosYhz0P+xPSjjz9BUQW3vIRGy22BhU+V5KbHxL0SUglHD8zYtkyhUvO//MKvsawqk7oX+I7XtDYu5rDiMDq/5WDU8VhURWx5wMy6wqJlqrDnl6Kp2sXlo6xCm2sZlIyHTKfNy+ctQnrbxl7NnBZuRutWsJVsjZnOl9M+lx/z7Cm5gieCvVAnCgtokRnW+PfVGlQbkerH4qVaH9hS+RyU7lZa4DZPrqe7kMXMUutUsArJWI4ldpSp0ZLwviOSS9DlYmfD6v4Wf1YIL+QHhpvnidkHWxdlhXdghQ0lbdSxWGEkmb22w== cardno:00050000603D";
      waiver = {
        justification = "OpenPGP smartcard attestation flow not yet wired in syna";
        expires = "2027-02-07";
      };
    }
    {
      key = "ssh-rsa AAAAB3NzaC1yc2EAAAADAQABAAACAQCxjlmg3Mccf7I8GV0XkiPrvO6AgBM+L0b4EbFaNPOQkdeo9NeMUmE5+PkscQuOS161qQtlWx41m6lXO8Bx+z6zY8AyCyYQVW7Ey4cj8ntjqlTJZhoBzARzGIoheF5RElMQ8qmz5u5+no0j6a+UPvcunioJ0AxYjQ0/rZZIKyfjU/BLOHC1F3lBDnRuX1rzDWfrmyoKMZSigX+gKGdseBk8MKZ9qWRvRe0F9CJ0mRVOkwWKdzscS/hIxr7CCqeG5OTbZNEwADnoFrdW1hWyeXVivUDyQWDth/9Jo75ri6VSCffU97LSZtX4+mKCRnuK4YTqR2rEBNrvSkSVePILybxsH5Q3Zwj7JZNR4rl4+uMphtnxbOeyuCqSjSpjUVuCGYE4W8yVDYNdfUYYJJGrCHz0hadxc5fTTZIStxally5rHAKN6t8eW2hHwtO/KUAMoixcXmPIhB12wx8dKn3i+9ShSyNZhumDY+tB4BQshwTtLuF2yg+CBGvazucu7bvj3OD4kpYgCrq4ei46oSN++qXHyFIPOMajn2Ps1iG1aOV2gPe0VgzG/EF7OtG8j6i93yoB+CyesDiFuh40ec/BzcJ3YZ45DiEOC0oW4TISiyIv47uUZrVsid6wqfuJLx7KwldYiB4x87ev1PvVekLlLi0wfXeRNlXrldc87KNnq/3Imw== cardno:000607447013";
      waiver = {
        justification = "OpenPGP smartcard attestation flow not yet wired in syna";
        expires = "2027-02-07";
      };
    }
    {
      key = "sk-ecdsa-sha2-nistp256@openssh.com AAAAInNrLWVjZHNhLXNoYTItbmlzdHAyNTZAb3BlbnNzaC5jb20AAAAIbmlzdHAyNTYAAABBBA5OvcNnTolp+OOi5tMFr2sDNRPNkEsAABpoTuuDlU8NhKkaC72fR/SbDIQmk28aRh6nTjLNZLjte56Ulr/zGf0AAAAEc3NoOg== jonas@s3c49";
      waiver = {
        justification = "FIDO2 SK attestation flow not yet wired for s3c49";
        expires = "2027-02-07";
      };
    }
    {
      key = "ecdsa-sha2-nistp256 AAAAE2VjZHNhLXNoYTItbmlzdHAyNTYAAAAIbmlzdHAyNTYAAABBBNtsMO333sa68V9uu5CMms6ShITJNpB2NRyyGzcj+7xVcyDvB28w3dKfjdbTmWUfm7CvjMAPd/h92yEkJW5zBQg= YubiKey Nano 4C PIV Slot 82";
      attestation = ./attestations/yubikey-nano-4c-piv-slot-82.syna;
    }
    {
      key = "sk-ecdsa-sha2-nistp256@openssh.com AAAAInNrLWVjZHNhLXNoYTItbmlzdHAyNTZAb3BlbnNzaC5jb20AAAAIbmlzdHAyNTYAAABBBM4+JYILBRHNwiu7AIMwWjVv/raJbpVJnw6F9VpSnr1GpBWK7eHrG+cS08kvA5KwF/CFzVOhnKs7fFU+eh4o+rMAAAAEc3NoOg== fafnir-tpm@jester";
      waiver = {
        justification = "fafnir attest fails (tss-esapi create_ak_2/load_ak TPM_RC_SIZE); fix pending in fafnir";
        expires = "2026-12-12";
      };
    }
    {
      key = "ssh-mldsa87-p384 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 fafnir-tpm@jester [mldsa87-p384]";
      attestation = ./attestations/jester-fafnir-mldsa87-p384.syna;
      requireUserVerification = false;
      comment = "fafnir TPM2 key on jester (UV enforced by fafnir/polkit, not TPM authPolicy)";
    }
    {
      key = "ecdsa-sha2-nistp384 AAAAE2VjZHNhLXNoYTItbmlzdHAzODQAAAAIbmlzdHAzODQAAABhBNmWZ80llJwhtHT7acS3kX5aVkUdvRC06s7PV7OUfHaJ6Kkf2SgGuP6Ws7RV7v/u9O1LGmmfrLZ6QeyjhXJ7ZTzsPz11owXy421xv8Ec7KyJikPTqahI8m7I/yEGDTvzHA== fafnir-tpm@jester [ecdsa-p384]";
      attestation = ./attestations/jester-fafnir-ecdsa-p384.syna;
      requireUserVerification = false;
      comment = "fafnir TPM2 key on jester (UV enforced by fafnir/polkit, not TPM authPolicy)";
    }
    {
      key = "ssh-mldsa44-ed25519 AAAAE3NzaC1tbGRzYTQ0LWVkMjU1MTkAAAVASyH2fY9z/DE7IKenDdcwUgZJ1GpC87aIzVFXvwvNV7Gon5mV02iD6Hso+qUemJ21gJgpKlaoaR+OZ9LiQj4ci1+KUpitts2WIKsPS9TRUlPj096YjZJo3fjOQuKtzpe/w+15Dl0xSTtaAQh+ByiCJnNgEhbUvJQMUtpxJTV+GKXj2/9xdn9PeOseWZzUu4PbZWu3etbAx5+EFQH4hlkuntksWGTbd8cnKdby73GwNxTfix14keNvgnYTEpdfTkh0L9VQSJyKHOikpCv4aeuFfay+O6q+KfsTGliUJIgnNISadDJtxK4cnBLPKLRM88F4x05JfE1m9A8QtCYcrJ9C6UzuhOd/fbTeADFDQ6/SVyvPF6n3DhzKCx1zpkRfSKuORYLRc0EDvWt+uEgfHv7sEkYdnG5eZowmA4eU70N8H0gppUPWW3/K1XyLypZ2NO21C/eb5OJnkxlb6qkUrwYrZVnZNlCzQLqT7BZEFND6nc3jIP3pgnY1+YqT+mN+vRbrQ/EFgABcitPGzkeud+n2aCVO+//VPi4CpH+QiMc058dlL6PNoAohWGpk229a8i5LXwX8D4iyeCb+50Te5W3GB5S9V5d/6MFVxzNsSxKV5EJnsACB/0TEXLrSoryH4cHlt293+Qy50umopsBjU+qs3IRBgMId6kkeTY+IfQVLj7tvrPiAoptzHihdh9KZ9nKN9oSUFfb1sX3JKit+XhfpbVBSIWdnXh/ui0HQD1Bf7PVz3QmtuaUZ1wir7dD0X4eGl89QXD7jrbIfCAekynPZ5pI/0PL5h0V8BfNNza4RPtjskyBZT4R99IwyZFU9Ad4u4xectbVaFXknkdiMExr7xIA/hvvbnZOTwzetqEXG7fd8JTPs5gddQwtZzzKnFvNPwVfYjSLbx/EUI6jnU7NMKlAK1Y5H+WPvEWzdWQpsacsf+IKHo8ARnzKsRofq6xQsHHcBkOlBmuiMzyrMi+EsQumvyOC2TE4ZKrX5pzN+Z9j4sfNsOwFEVhwaBwOJk/UEHhbTUwBAh7laVRt0YNjYVIHw+UKzUVnvbl5hLBe010hAEP7QYazWNM+m/ADN9iUDE54f9mdK+OJUY7nPO5nvgzMwNQ08PIf/NF/FH8f5FZEpP7mSbSsdyjK1eo5RjRU+zFPiKMs0lyDFf9p47nII6t/qoVKqw3lBI+jHIVqgrZ6DkcyBeO6y43BgIgWCWISM0JNwXeJLhVYWWk0nLN0lpqrQRSqfQaz2xansbdhATvXAk5pbn1bVRgA4+wCGbmU4tL6onPERmLwftiAF9HugkvT4BVOnrU0H5N4PJoYT5YfoxDsBPsr4tPh8EtN2yegAgqDRl0GfhlmuOlaOOQ8SQj5fRGVW7F0gCAqqbdIclkorPTh6Hy0kVnI7KF8SQNDKKMvDdWvxoPSXUW5NyX38Vlu5E/dexFHd6uE61/daDSzfUBa11FzwnUyAkcsZIeBLpAASgugn2vMqGxQY5eVTcMeCc5pLbvlDhA3gNHohqnA43lZ5mdEFmjZeXSoau//+IKtGXi3GWeLIDYCy48Hhoyu75+zvdEzi1n8kgE8Lfq/pZxkFte9qN+Z1qKrV7qVv0E3OUpgBcaypZe+YopS2J4boYf+kVx3XJhtVTWRliMSy9K8KS6RRbOGN2ZQhwtwW7pluAsYKMDARF1YRD9cSUrk9u5EAy84ywIrb0jmR75YpbDsDS/vl0QYuUi2IgulUIzD9yv+qC9JpN2lbcmFry85FQK2zeQOL0GSowc1vkqYxtYoJiprY2F7B8qckHfTe fafnir-tpm@jester [mldsa44-ed25519]";
      waiver = {
        justification = "temporary mainline OpenSSH PQ fallback key alongside mldsa87-p384";
        expires = "2027-02-07";
      };
    }
  ];
}
