import { createRequire } from 'node:module';
import path from 'node:path';
import { pathToFileURL } from 'node:url';

// Exécuté via `npx tsx` depuis ..\rzmedical\backend pour utiliser ses dépendances locales
const backendDir = process.cwd();
const require = createRequire(path.join(backendDir, 'package.json'));

const bcrypt = require('bcryptjs');
const { PrismaPg } = require('@prisma/adapter-pg');

const databaseUrl = process.env.DATABASE_URL;
if (!databaseUrl || !databaseUrl.includes('test')) {
  throw new Error('DATABASE_URL doit pointer vers une base de test (contenant "test").');
}

async function main() {
  const prismaClientModule = await import(
    pathToFileURL(path.join(backendDir, 'generated', 'prisma', 'client.ts')).href
  );
  const PrismaClient = prismaClientModule.PrismaClient;

  const prisma = new PrismaClient({
    adapter: new PrismaPg({ connectionString: databaseUrl }),
  });

  try {
    const clientEmail = process.env.E2E_CLIENT_EMAIL || 'client.e2e@rzmedical.test';
    const clientPassword = process.env.E2E_CLIENT_PASSWORD || 'Client@RZ2024!';
    const hash = await bcrypt.hash(clientPassword, 10);

    let category = await prisma.categorie.findFirst();
    if (!category) {
      category = await prisma.categorie.create({
        data: { nom: 'Diagnostic', visible: true },
      });
    }

    await prisma.utilisateur.upsert({
      where: {
        email_typeUtilisateur: {
          email: clientEmail,
          typeUtilisateur: 'CLIENT',
        },
      },
      update: {
        motDePasseHash: hash,
        prenom: 'Client',
        nom: 'Test',
        matriculeFiscale: '1234567/A/M/000',
        activiteCategoryId: category.id,
      },
      create: {
        email: clientEmail,
        motDePasseHash: hash,
        prenom: 'Client',
        nom: 'Test',
        telephone: '20000000',
        adresse: 'Tunis',
        matriculeFiscale: '1234567/A/M/000',
        activiteCategoryId: category.id,
        typeUtilisateur: 'CLIENT',
      },
    });

    const currentYear = new Date().getFullYear();
    await prisma.exercice.upsert({
      where: { annee: currentYear },
      update: { isActif: true },
      create: {
        annee: currentYear,
        label: `Exercice ${currentYear}`,
        dateDebut: new Date(`${currentYear}-01-01T00:00:00.000Z`),
        dateFin: new Date(`${currentYear}-12-31T23:59:59.999Z`),
        isActif: true,
      },
    });

    const productCount = await prisma.produit.count();
    if (productCount === 0) {
      const subcat = await prisma.sousCategorie.upsert({
        where: { nom_categorieId: { nom: 'Tensiomètres', categorieId: category.id } },
        update: {},
        create: { nom: 'Tensiomètres', categorieId: category.id },
      });
      const marque = await prisma.marque.upsert({
        where: { nom_categorieId: { nom: 'Omron', categorieId: category.id } },
        update: {},
        create: { nom: 'Omron', categorieId: category.id },
      });
      await prisma.produit.create({
        data: {
          nom: 'Tensiomètre automatique M3 Comfort',
          reference: 'RZM-TEST-001',
          description: 'Produit de test E2E inséré localement.',
          prix: '289.000',
          stock: 20,
          remise: '0.000',
          disponible: true,
          disponibleALaVente: true,
          sousCategorieId: subcat.id,
          marqueId: marque.id,
          images: [],
          motsCles: ['tensiometre', 'diagnostic', 'test'],
        },
      });
    }

    console.log(`✅ Client E2E prêt : ${clientEmail} / ${clientPassword}`);
  } finally {
    await prisma.$disconnect();
  }
}

main().catch((err) => {
  console.error('Erreur seed-test-client:', err);
  process.exit(1);
});

