-- Night-shift sorting machines: at most eight codes each, published versions,
-- consecutive box labels and stop/release bookkeeping.
--
-- A "code" is a physical label position 1..8 on one machine. A code is
-- occupied while a microcluster center sits on it and empty after it has been
-- released. `occupancy` counts how many times the code has been filled; box
-- labels carry it so an old label still reads back the center it was pasted
-- under. `last_label_no` is the highest box-label number ever used for the
-- code, so same-machine same-code labels stay consecutively numbered across
-- occupancies.
CREATE TABLE machines (
    id uuid PRIMARY KEY,
    name text NOT NULL UNIQUE,
    current_version uuid,
    created_by uuid REFERENCES users(id),
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE codebook_versions (
    id uuid PRIMARY KEY,
    machine_id uuid NOT NULL REFERENCES machines(id),
    request_key text,
    status text NOT NULL CHECK (status IN ('installed','rejected','superseded')),
    basis_version uuid REFERENCES codebook_versions(id),
    gate_value double precision NOT NULL,
    gate_eligible boolean NOT NULL,
    radius double precision NOT NULL CHECK (radius BETWEEN 0.14 AND 0.65),
    dataset_id uuid NOT NULL REFERENCES datasets(id),
    dataset_sha256 char(64) NOT NULL,
    codebook jsonb NOT NULL CHECK (jsonb_typeof(codebook) = 'array'),
    retained_codes jsonb NOT NULL CHECK (jsonb_typeof(retained_codes) = 'array'),
    filled_codes jsonb NOT NULL CHECK (jsonb_typeof(filled_codes) = 'array'),
    empty_codes jsonb NOT NULL CHECK (jsonb_typeof(empty_codes) = 'array'),
    confirmed_empty_codes jsonb NOT NULL CHECK (jsonb_typeof(confirmed_empty_codes) = 'array'),
    failure text,
    created_by uuid REFERENCES users(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    installed_at timestamptz,
    UNIQUE (machine_id, request_key),
    CHECK ((status IN ('installed','superseded')) = (installed_at IS NOT NULL)),
    CHECK (gate_eligible = (status <> 'rejected'))
);

CREATE UNIQUE INDEX one_installed_version ON codebook_versions (machine_id) WHERE status = 'installed';
CREATE UNIQUE INDEX one_version_per_request ON codebook_versions (machine_id, request_key)
    WHERE request_key IS NOT NULL;

CREATE TABLE machine_slots (
    machine_id uuid NOT NULL REFERENCES machines(id),
    code smallint NOT NULL CHECK (code BETWEEN 1 AND 8),
    state text NOT NULL DEFAULT 'empty' CHECK (state IN ('empty','occupied')),
    center jsonb CHECK (center IS NULL OR jsonb_typeof(center) = 'object'),
    center_version uuid REFERENCES codebook_versions(id),
    occupancy integer NOT NULL DEFAULT 0 CHECK (occupancy >= 0),
    last_label_no integer NOT NULL DEFAULT 0 CHECK (last_label_no >= 0),
    first_label_no integer,
    stop_last_label integer CHECK (stop_last_label IS NULL OR stop_last_label >= 1),
    stop_source text CHECK (stop_source IN ('online','offline')),
    stopped_at timestamptz,
    PRIMARY KEY (machine_id, code),
    CHECK ((state = 'occupied') = (center IS NOT NULL)),
    CHECK ((state = 'occupied') = (center_version IS NOT NULL)),
    CHECK ((stop_last_label IS NULL) = (stop_source IS NULL)),
    CHECK (state = 'occupied' OR stop_last_label IS NULL),
    CHECK ((state = 'occupied') = (first_label_no IS NOT NULL))
);

CREATE TABLE box_labels (
    machine_id uuid NOT NULL REFERENCES machines(id),
    code smallint NOT NULL CHECK (code BETWEEN 1 AND 8),
    occupancy integer NOT NULL CHECK (occupancy >= 1),
    label_no integer NOT NULL CHECK (label_no >= 1),
    observation jsonb NOT NULL CHECK (jsonb_typeof(observation) = 'object'),
    center jsonb NOT NULL CHECK (jsonb_typeof(center) = 'object'),
    decision text NOT NULL CHECK (decision IN ('matched','review')),
    source text NOT NULL CHECK (source IN ('online','offline')),
    verified boolean NOT NULL DEFAULT false,
    recorded_by uuid REFERENCES users(id),
    recorded_at timestamptz NOT NULL DEFAULT now(),
    verified_by uuid REFERENCES users(id),
    verified_at timestamptz,
    PRIMARY KEY (machine_id, code, occupancy, label_no),
    UNIQUE (machine_id, code, label_no),
    CHECK (verified = (verified_at IS NOT NULL))
);

CREATE TABLE stop_reports (
    machine_id uuid NOT NULL REFERENCES machines(id),
    code smallint NOT NULL CHECK (code BETWEEN 1 AND 8),
    occupancy integer NOT NULL CHECK (occupancy >= 1),
    last_label integer NOT NULL CHECK (last_label >= 1),
    source text NOT NULL CHECK (source IN ('online','offline')),
    reported_by uuid REFERENCES users(id),
    reported_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (machine_id, code, occupancy)
);

CREATE TABLE code_releases (
    machine_id uuid NOT NULL REFERENCES machines(id),
    code smallint NOT NULL CHECK (code BETWEEN 1 AND 8),
    occupancy integer NOT NULL CHECK (occupancy >= 1),
    through integer NOT NULL CHECK (through >= 1),
    released_by uuid REFERENCES users(id),
    released_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (machine_id, code, occupancy)
);

CREATE INDEX machines_recent ON machines (created_at DESC, id DESC);
CREATE INDEX versions_recent ON codebook_versions (machine_id, created_at DESC, id DESC);
CREATE INDEX labels_by_machine ON box_labels (machine_id, code, occupancy, label_no);
CREATE INDEX labels_recent ON box_labels (machine_id, recorded_at DESC);
CREATE INDEX releases_recent ON code_releases (machine_id, released_at DESC);
