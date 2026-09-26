use strict; use Image::ExifTool; use Image::ExifTool::Canon; use Image::ExifTool::Exif; use JSON::PP;
my @want = (['CameraSettings',3],['CameraSettings',17],['CameraSettings',20],['ShotInfo',7],['CameraSettings',5],['CameraSettings',7],['CameraSettings',34],['FileInfo',23],['FileInfo',61],
 ['Processing',10],['LightingOpt',5],['AFConfig',5],['AFConfig',6],['AFConfig',19],['AFConfig',20],['AFConfig',21],
 ['AFConfig',24],['AFConfig',26],['AFConfig',27],['AFConfig',28],['AFConfig',29],['AFConfig',2],['AFConfig',3],['AFInfo2',1]);
my %out;
no strict 'refs';
for my $w (@want) {
  my ($t,$i)=@$w; my $info = ${"Image::ExifTool::Canon::$t"}{$i};
  $info = $$info[0] if ref $info eq 'ARRAY';
  my $pc = $$info{PrintConv}; my %h;
  for my $k (keys %$pc) { next if $k eq 'OTHER' or $k eq 'Notes' or $k eq 'BITMASK' or ref $$pc{$k}; $h{$k}=$$pc{$k}; }
  $out{"$t.$i.$$info{Name}"} = \%h;
}
my $o = $Image::ExifTool::Exif::Main{0x112}; $o = $$o[0] if ref $o eq 'ARRAY';
my %h; my $pc=$$o{PrintConv}; for my $k (keys %$pc){ next if ref $$pc{$k}; $h{$k}=$$pc{$k}; } $out{'IFD0.274.Orientation'}=\%h;
print JSON::PP->new->canonical->pretty->encode(\%out);
