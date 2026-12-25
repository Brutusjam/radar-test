file(GLOB FONTS "${CMAKE_CURRENT_LIST_DIR}/fonts/*.c")
idf_component_register(SRCS model.c raster.c air.c detail.c today.c setup.c ui.c ${FONTS} INCLUDE_DIRS . REQUIRES json)
