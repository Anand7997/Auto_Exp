import fs from 'fs';
import path from 'path';
import { fileURLToPath } from 'url';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const target = path.join(__dirname, '.env');

try {
  if (fs.existsSync(target)) {
    console.log('.env already exists. Edit .env directly for configuration changes.');
  } else {
    console.log('Create .env in the project root, then edit it directly for configuration changes.');
  }
} catch (error) {
  console.error(`Unable to prepare .env: ${error.message}`);
  process.exit(1);
}
