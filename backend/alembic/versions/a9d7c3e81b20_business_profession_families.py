from alembic import op
import sqlalchemy as sa

revision = "a9d7c3e81b20"
down_revision = "f6a91c2d8e40"
branch_labels = None
depends_on = None

FAMILIES = [
    ("Agriculture et environnement", "agriculture-environnement"),
    ("Artisanat et ameublement", "artisanat-ameublement"),
    ("Bâtiment et construction", "batiment-construction"),
    ("Commerce et distribution", "commerce-distribution"),
    ("Culture, médias et communication", "culture-medias-communication"),
    ("Finance et administration", "finance-administration"),
    ("Industrie et maintenance", "industrie-maintenance"),
    ("Informatique et numérique", "informatique-numerique"),
    ("Mode, beauté et habillement", "mode-beaute-habillement"),
    ("Restauration et hôtellerie", "restauration-hotellerie"),
    ("Santé et services sociaux", "sante-services-sociaux"),
    ("Sciences, droit et ingénierie", "sciences-droit-ingenierie"),
    ("Services aux personnes", "services-aux-personnes"),
    ("Transport et logistique", "transport-logistique"),
    ("Éducation et formation", "education-formation"),
    ("Élevage et pêche", "elevage-peche"),
]


def upgrade():
    op.create_table(
        "business_profession_families",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(150), nullable=False),
        sa.Column("normalized_name", sa.String(150), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column(
            "is_active", sa.Boolean(),
            nullable=False, server_default=sa.true()
        ),
        sa.Column(
            "sort_order", sa.Integer(),
            nullable=False, server_default="0"
        ),
        sa.Column(
            "created_at", sa.DateTime(),
            nullable=False, server_default=sa.func.now()
        ),
        sa.UniqueConstraint(
            "normalized_name",
            name="uq_business_profession_family_normalized",
        ),
    )

    op.add_column(
        "business_professions",
        sa.Column("family_id", sa.Integer(), nullable=True),
    )

    op.create_index(
        "ix_business_professions_family_id",
        "business_professions",
        ["family_id"],
    )

    op.create_foreign_key(
        "fk_business_professions_family_id",
        "business_professions",
        "business_profession_families",
        ["family_id"],
        ["id"],
        ondelete="RESTRICT",
    )

    family_table = sa.table(
        "business_profession_families",
        sa.column("name", sa.String(150)),
        sa.column("normalized_name", sa.String(150)),
        sa.column("is_active", sa.Boolean()),
        sa.column("sort_order", sa.Integer()),
    )

    rows = [
        {
            "name": op.inline_literal(name),
            "normalized_name": op.inline_literal(key),
            "is_active": op.inline_literal(True),
            "sort_order": op.inline_literal(position),
        }
        for position, (name, key) in enumerate(FAMILIES, start=1)
    ]

    op.bulk_insert(family_table, rows, multiinsert=False)

    op.execute("""
        UPDATE business_professions AS p
        SET family_id = f.id
        FROM business_profession_families AS f
        WHERE lower(btrim(
            split_part(
                split_part(
                    p.description,
                    'Métier du domaine ',
                    2
                ),
                '. Activité professionnelle',
                1
            )
        )) = lower(f.name);
    """)

    # Validation effectuée directement par PostgreSQL.
    # Toute anomalie provoque une erreur et annule la transaction.
    op.execute("""
        DO $$
        DECLARE
            total_count INTEGER;
            active_count INTEGER;
            unassigned_count INTEGER;
            family_count INTEGER;
            bad_family_count INTEGER;
        BEGIN
            SELECT COUNT(*)
            INTO total_count
            FROM business_professions;

            SELECT COUNT(*)
            INTO active_count
            FROM business_professions
            WHERE is_active IS TRUE;

            SELECT COUNT(*)
            INTO unassigned_count
            FROM business_professions
            WHERE family_id IS NULL;

            SELECT COUNT(*)
            INTO family_count
            FROM business_profession_families;

            SELECT COUNT(*)
            INTO bad_family_count
            FROM (
                SELECT f.id
                FROM business_profession_families f
                LEFT JOIN business_professions p
                    ON p.family_id = f.id
                GROUP BY f.id
                HAVING COUNT(p.id) <> 14
            ) AS invalid_families;

            IF total_count <> 224 THEN
                RAISE EXCEPTION
                    'Catalogue invalide : % métiers au lieu de 224',
                    total_count;
            END IF;

            IF active_count <> 224 THEN
                RAISE EXCEPTION
                    'Nombre de métiers actifs invalide : %',
                    active_count;
            END IF;

            IF family_count <> 16 THEN
                RAISE EXCEPTION
                    'Nombre de familles invalide : %',
                    family_count;
            END IF;

            IF unassigned_count <> 0 THEN
                RAISE EXCEPTION
                    '% métiers sans famille',
                    unassigned_count;
            END IF;

            IF bad_family_count <> 0 THEN
                RAISE EXCEPTION
                    '% familles ne possèdent pas exactement 14 métiers',
                    bad_family_count;
            END IF;
        END $$;
    """)

    op.alter_column(
        "business_professions",
        "family_id",
        existing_type=sa.Integer(),
        nullable=False,
    )


def downgrade():
    op.drop_constraint(
        "fk_business_professions_family_id",
        "business_professions",
        type_="foreignkey",
    )

    op.drop_index(
        "ix_business_professions_family_id",
        table_name="business_professions",
    )

    op.drop_column("business_professions", "family_id")
    op.drop_table("business_profession_families")
