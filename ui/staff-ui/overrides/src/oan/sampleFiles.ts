// The sample file of each bulk upload: the template file of the import
// configuration, shown as "Download sample file" in the Import from file dialog.
//
// The files are the ones in the repository's import-templates/ folder; the
// staff UI image serves them under /import-templates/ (docker/staff-ui/Dockerfile).
// The key is the import configuration's data model id.
export type SampleFile = { href: string; fileName: string };

const SAMPLE_FILES: Record<string, string> = {
    // Staff Import
    '7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a21': 'Staff_Import_Template.xlsx',
};

/** The sample file of an import configuration's data model, or null when it has none. */
export function sampleFileFor(dataModelId: unknown): SampleFile | null {
    const fileName = typeof dataModelId === 'string' ? SAMPLE_FILES[dataModelId] : undefined;
    return fileName ? { href: `/import-templates/${fileName}`, fileName } : null;
}

type Translations = ((key: string) => string) & { has?: (key: string) => boolean };

const LABEL_KEY = 'oan_download_sample_file';

/** The link text: the registry's translation, else English. */
export function sampleFileLabel(translations: Translations): string {
    try {
        if (translations.has?.(LABEL_KEY)) return translations(LABEL_KEY);
    } catch {
        // next-intl throws for some malformed keys; fall through to English.
    }
    return 'Download sample file';
}
