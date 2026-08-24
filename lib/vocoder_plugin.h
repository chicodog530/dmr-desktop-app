/*
 * Vocoder Plugin Interface Definition
 */
 
#ifndef VOCODER_PLUGIN_H
#define VOCODER_PLUGIN_H

#include <cinttypes>

class Vocoder
{
public:
	Vocoder() {}
	virtual ~Vocoder() {}
	virtual void decode_2400x1200(int16_t *pcm, uint8_t *codec) = 0;
	virtual void decode_2450x1150(int16_t *pcm, uint8_t *codec) = 0;
	virtual void decode_2450(int16_t *pcm, uint8_t *codec) = 0;
	virtual void encode_2400x1200(int16_t *pcm, uint8_t *codec) = 0;
	virtual void encode_2450x1150(int16_t *pcm, uint8_t *codec) = 0;
	virtual void encode_2450(int16_t *pcm, uint8_t *codec) = 0;
};

typedef Vocoder* create_t();
typedef void destry_t(Vocoder *);

#endif // VOCODER_PLUGIN_H
