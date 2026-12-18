-- ============================================================
-- Date initiale pentru instalarea la beneficiar - Campus Sports Booking
-- ============================================================
-- Spre deosebire de db/init/02_seed.sql aici nu sunt date de test: fara utilizatori,
-- rezervari, liste de asteptare sau notificari. Doar ce trebuie ca aplicatia sa poata
-- fi folosita din prima zi: sporturile, terenurile / bazinul si programul lor.
--
-- Contul de administrator NU se pune aici (parola ar ajunge in repo). Se creeaza dupa
-- pornire cu:
--   docker compose exec backend python -m app.scripts.create_admin <email> <parola> <prenume> <nume>
--
-- Preturile si programul sunt cele discutate cu beneficiarul; se pot schimba ulterior
-- din panoul de administrare.

-- 1. Sporturi
INSERT INTO sport_types (label) VALUES
('Fotbal'),
('Baschet'),
('Inot'),
('Tenis'),
('Fitness');

-- 2. Terenuri si bazin
INSERT INTO resources (sport_type_id, name, description, price_per_hour, is_active) VALUES
((SELECT id FROM sport_types WHERE label = 'Fotbal'),  'Teren Fotbal Central', 'Teren de fotbal cu gazon sintetic', 100.00, TRUE),
((SELECT id FROM sport_types WHERE label = 'Baschet'), 'Teren Baschet 1',      'Teren de baschet in aer liber',     50.00,  TRUE),
((SELECT id FROM sport_types WHERE label = 'Inot'),    'Bazin Olimpic',        'Bazin de inot semi-olimpic',        80.00,  TRUE),
((SELECT id FROM sport_types WHERE label = 'Tenis'),   'Teren Tenis 1',        'Teren de tenis cu zgura',           60.00,  TRUE),
((SELECT id FROM sport_types WHERE label = 'Fitness'), 'Sala Fitness',         'Sala de fitness cu aparate',        20.00,  TRUE);

-- 3. Programul de functionare
-- day_of_week: 0 = duminica, 1 = luni ... 6 = sambata. Duminica totul e inchis.
INSERT INTO resource_schedules (resource_id, day_of_week, open_time, close_time)
SELECT r.id, zile.zi, zile.deschide, zile.inchide
FROM resources r
JOIN (VALUES
    -- fotbal: luni-vineri 08-22, sambata 09-18
    ('Teren Fotbal Central', 1, TIME '08:00', TIME '22:00'),
    ('Teren Fotbal Central', 2, TIME '08:00', TIME '22:00'),
    ('Teren Fotbal Central', 3, TIME '08:00', TIME '22:00'),
    ('Teren Fotbal Central', 4, TIME '08:00', TIME '22:00'),
    ('Teren Fotbal Central', 5, TIME '08:00', TIME '22:00'),
    ('Teren Fotbal Central', 6, TIME '09:00', TIME '18:00'),
    -- baschet: luni-vineri 08-22
    ('Teren Baschet 1', 1, TIME '08:00', TIME '22:00'),
    ('Teren Baschet 1', 2, TIME '08:00', TIME '22:00'),
    ('Teren Baschet 1', 3, TIME '08:00', TIME '22:00'),
    ('Teren Baschet 1', 4, TIME '08:00', TIME '22:00'),
    ('Teren Baschet 1', 5, TIME '08:00', TIME '22:00'),
    -- bazin: luni-vineri 07-21
    ('Bazin Olimpic', 1, TIME '07:00', TIME '21:00'),
    ('Bazin Olimpic', 2, TIME '07:00', TIME '21:00'),
    ('Bazin Olimpic', 3, TIME '07:00', TIME '21:00'),
    ('Bazin Olimpic', 4, TIME '07:00', TIME '21:00'),
    ('Bazin Olimpic', 5, TIME '07:00', TIME '21:00'),
    -- tenis: luni-vineri 08-21, sambata 09-18 (ca in migrarea 0003, IP-80)
    ('Teren Tenis 1', 1, TIME '08:00', TIME '21:00'),
    ('Teren Tenis 1', 2, TIME '08:00', TIME '21:00'),
    ('Teren Tenis 1', 3, TIME '08:00', TIME '21:00'),
    ('Teren Tenis 1', 4, TIME '08:00', TIME '21:00'),
    ('Teren Tenis 1', 5, TIME '08:00', TIME '21:00'),
    ('Teren Tenis 1', 6, TIME '09:00', TIME '18:00'),
    -- fitness: luni-vineri 07-21, sambata 09-15
    ('Sala Fitness',  1, TIME '07:00', TIME '21:00'),
    ('Sala Fitness',  2, TIME '07:00', TIME '21:00'),
    ('Sala Fitness',  3, TIME '07:00', TIME '21:00'),
    ('Sala Fitness',  4, TIME '07:00', TIME '21:00'),
    ('Sala Fitness',  5, TIME '07:00', TIME '21:00'),
    ('Sala Fitness',  6, TIME '09:00', TIME '15:00')
) AS zile(resursa, zi, deschide, inchide) ON zile.resursa = r.name;
