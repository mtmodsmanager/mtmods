# *-* encoding: utf-8 *-*
import os
import json
import codecs

# Изменить название модуля, откуда происходит импорт, если нужно
from coefsFrom_03_07_25 import (
    PATH_TO_DIR,
    default_segments, 
    default_average,
    mtr_coefs_averages, 
    mtr_segments
)


OUTPUT_JSON_FILENAME_MAPPING = {
    'default_avg.json': default_average,
    'default_seg.json': default_segments,
    'main_coefs_averages.json': mtr_coefs_averages,
    'main_segments.json': mtr_segments,
}


def convert():
    outputDir = os.path.join(PATH_TO_DIR, 'JSONified')
    if not os.path.exists(outputDir):
        print("Create directory %s" % outputDir)
        os.makedirs(outputDir)

    for filename, data in OUTPUT_JSON_FILENAME_MAPPING.items():
        filepath = os.path.join(outputDir, filename)
        with codecs.open(filepath, 'w', encoding='utf-8') as file:
            json.dump(data, file, ensure_ascii=False, indent=4)
            print("File %s created" % filepath)


if __name__ == "__main__":
    convert()