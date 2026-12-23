# Synthetic SCF/SP fixtures

These are hand-authored synthetic logs for transport and parser tests.
They contain no real ORCA output or scientific calculation results.

| Fixture | SCF | Final energy (Eh) | Iteration energies (Eh) |
|---|---|---|---|
| converged.out | converged, 3 cycles | -75.1234567890 | -75.0, -75.12345, -75.123456789 |
| unconverged.out | failed | -74.9 | -75.0, -74.9 |

Both logs contain a normal termination marker. The second tests the
distinction between normal process completion and scientific success.
